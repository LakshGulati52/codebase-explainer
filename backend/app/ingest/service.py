"""Runs indexing jobs and records their progress in the repositories table."""

import hashlib
import logging
import threading

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from app import usage
from app.config import get_settings
from app.db import get_engine
from app.embeddings import Embedder, EmbeddingError, batches, document_text, open_embedder
from app.ingest import limits
from app.ingest.archive import SourceFile, read_archive
from app.ingest.chunking import build_search_text, chunk_source
from app.ingest.errors import IngestError, ServerBusy
from app.ingest.github import GitHub, Snapshot
from app.models import Chunk, File, Repository

logger = logging.getLogger(__name__)

ACTIVE = ("pending", "indexing")

# One job at a time: the free server has 512 MB of memory.
_one_at_a_time = threading.Lock()


def open_github() -> GitHub:
    token = get_settings().github_token
    return GitHub(token.get_secret_value() if token else None)


def fail_stale_jobs(db: Session) -> None:
    """If the server restarts mid-job, nothing else would ever finish that row."""
    age = text(f"interval '{limits.STALE_AFTER_MINUTES} minutes'")
    db.execute(
        update(Repository)
        .where(Repository.status.in_(ACTIVE), Repository.last_active_at < func.now() - age)
        .values(status="failed", error="Indexing was interrupted. Please try again.")
    )
    db.commit()


def queue_repository(db: Session, snapshot: Snapshot) -> tuple[Repository, bool]:
    """Return the row for this commit, and whether the caller must start a job."""
    fail_stale_jobs(db)
    same_commit = (
        Repository.owner == snapshot.owner,
        Repository.name == snapshot.name,
        Repository.commit_sha == snapshot.commit_sha,
    )
    existing = db.scalar(select(Repository).where(*same_commit))
    model = get_settings().embedding_model
    if existing and not _needs_job(existing, model):
        return existing, False

    active = select(func.count()).select_from(Repository).where(Repository.status.in_(ACTIVE))
    if db.scalar(active) >= limits.MAX_ACTIVE_JOBS:
        raise ServerBusy("Other repositories are being indexed. Try again in a minute.")

    # If two people submit the same link at once, the database lets exactly one
    # of these statements return a row, so only one job starts.
    statement = (
        insert(Repository)
        .values(owner=snapshot.owner, name=snapshot.name, commit_sha=snapshot.commit_sha)
        .on_conflict_do_update(
            constraint="uq_repositories_snapshot",
            set_={"status": "pending", "error": None, "last_active_at": func.now()},
            # The same rule as _needs_job, checked again inside the database.
            where=or_(
                Repository.status == "failed",
                and_(
                    Repository.status == "ready",
                    Repository.embedding_model.is_distinct_from(model),
                ),
            ),
        )
        .returning(Repository.id)
    )
    started = db.scalar(statement) is not None
    db.commit()
    db.expire_all()
    return db.scalars(select(Repository).where(*same_commit)).one(), started


def _needs_job(repo: Repository, model: str) -> bool:
    """Retry failures, and redo repositories embedded with a different model."""
    return repo.status == "failed" or (repo.status == "ready" and repo.embedding_model != model)


def index_repository(repository_id: int) -> None:
    """The background job. Every outcome ends as 'ready' or 'failed'."""
    with _one_at_a_time:
        try:
            _index(repository_id)
        except (IngestError, EmbeddingError) as exc:
            _set_status(repository_id, "failed", str(exc))
        except Exception:
            logger.exception("Indexing repository %s failed", repository_id)
            _set_status(repository_id, "failed", "Something went wrong while indexing.")


def _index(repository_id: int) -> None:
    embedder = open_embedder()
    try:
        with Session(get_engine()) as db:
            repo = db.get_one(Repository, repository_id)
            snapshot = Snapshot(repo.owner, repo.name, repo.commit_sha)
            repo.status = "indexing"
            chunks = select(Chunk.id).where(Chunk.repository_id == repository_id).limit(1)
            # After a failure, chunks from the same model are kept and only finished off.
            can_resume = repo.embedding_model == embedder.model and db.scalar(chunks) is not None
            db.commit()

        if not can_resume:
            _store_chunks(repository_id, snapshot, embedder.model)
        _embed_chunks(repository_id, embedder)
    finally:
        embedder.close()


def _store_chunks(repository_id: int, snapshot: Snapshot, model: str) -> None:
    # No database connection is held during the slow part.
    with open_github() as github:
        contents = read_archive(github.download(snapshot))
    rows = [_build_rows(repository_id, source, model) for source in contents.files]
    if sum(len(chunks) for _, chunks in rows) > limits.MAX_CHUNKS:
        raise IngestError(f"Repository has too much code (limit: {limits.MAX_CHUNKS} chunks).")

    # One transaction: either every chunk is stored or none are.
    with Session(get_engine()) as db, db.begin():
        db.execute(delete(File).where(File.repository_id == repository_id))
        db.add_all([file for file, _ in rows])
        db.flush()  # gives each file its id
        for file, chunks in rows:
            for chunk in chunks:
                chunk.file_id = file.id
            db.add_all(chunks)
        repo = db.get_one(Repository, repository_id)
        repo.embedding_model = model
        repo.skipped_files = contents.skipped


def _embed_chunks(repository_id: int, embedder: Embedder) -> None:
    """Fill in missing vectors, saving after every batch so a retry can continue."""
    with Session(get_engine()) as db:
        _reuse_vectors(db, repository_id)
        missing = db.execute(
            select(Chunk.id, File.path, Chunk.symbol, Chunk.content)
            .join(File, File.id == Chunk.file_id)
            .where(Chunk.repository_id == repository_id, Chunk.embedding.is_(None))
            .order_by(Chunk.id)
        ).all()

    texts = [document_text(path, symbol, content) for _, path, symbol, content in missing]
    allowance = usage.Limit("all-chunks", get_settings().daily_chunks, usage.DAY, "")
    for batch in batches(texts):
        with Session(get_engine()) as db:
            if usage.take(db, allowance, amount=batch.stop - batch.start):
                raise IngestError(
                    "The site has indexed as much new code as it can today. Finished work is "
                    "saved, so submitting the repository again tomorrow continues from here."
                )
        vectors = embedder.embed_documents(texts[batch])
        with Session(get_engine()) as db, db.begin():
            db.execute(
                update(Chunk),
                [
                    {"id": row.id, "embedding": vector}
                    for row, vector in zip(missing[batch], vectors, strict=True)
                ],
            )
            # Waiting jobs are alive too: they are queued behind this one.
            db.execute(
                update(Repository)
                .where(Repository.status.in_(ACTIVE))
                .values(last_active_at=func.now())
            )

    with Session(get_engine()) as db, db.begin():
        repo = db.get_one(Repository, repository_id)
        repo.status = "ready"
        repo.error = None


def _reuse_vectors(db: Session, repository_id: int) -> None:
    """Copy vectors for code we have already embedded, in any repository."""
    known = aliased(Chunk)
    db.execute(
        update(Chunk)
        .where(
            Chunk.repository_id == repository_id,
            Chunk.embedding.is_(None),
            Chunk.embedding_key == known.embedding_key,
            known.embedding.is_not(None),
        )
        .values(embedding=known.embedding)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def _build_rows(repository_id: int, source: SourceFile, model: str) -> tuple[File, list[Chunk]]:
    file = File(
        repository_id=repository_id,
        path=source.path,
        language=source.language,
        content=source.content,
    )
    chunks = [
        Chunk(
            repository_id=repository_id,
            kind=chunk.kind,
            symbol=chunk.symbol,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            content=chunk.content,
            search_text=build_search_text(source.path, chunk.symbol, chunk.content),
            embedding_key=_embedding_key(
                model, document_text(source.path, chunk.symbol, chunk.content)
            ),
        )
        for chunk in chunk_source(source.language, source.content)
    ]
    return file, chunks


def _embedding_key(model: str, embedded_text: str) -> str:
    return hashlib.sha256(f"{model}\n{embedded_text}".encode()).hexdigest()


def _set_status(repository_id: int, status: str, error: str) -> None:
    with Session(get_engine()) as db, db.begin():
        db.execute(
            update(Repository)
            .where(Repository.id == repository_id)
            .values(status=status, error=error)
        )
