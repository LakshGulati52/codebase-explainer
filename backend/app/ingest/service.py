"""Runs indexing jobs and records their progress in the repositories table."""

import logging
import threading

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.ingest import limits
from app.ingest.archive import SourceFile, read_archive
from app.ingest.chunking import build_search_text, chunk_python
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
        .where(Repository.status.in_(ACTIVE), Repository.queued_at < func.now() - age)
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
    if existing and existing.status != "failed":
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
            set_={"status": "pending", "error": None, "queued_at": func.now()},
            where=Repository.status == "failed",
        )
        .returning(Repository.id)
    )
    started = db.scalar(statement) is not None
    db.commit()
    db.expire_all()
    return db.scalars(select(Repository).where(*same_commit)).one(), started


def index_repository(repository_id: int) -> None:
    """The background job. Every outcome ends as 'ready' or 'failed'."""
    with _one_at_a_time:
        try:
            _index(repository_id)
        except IngestError as exc:
            _set_status(repository_id, "failed", str(exc))
        except Exception:
            logger.exception("Indexing repository %s failed", repository_id)
            _set_status(repository_id, "failed", "Something went wrong while indexing.")


def _index(repository_id: int) -> None:
    with Session(get_engine()) as db:
        repo = db.get_one(Repository, repository_id)
        snapshot = Snapshot(repo.owner, repo.name, repo.commit_sha)
        repo.status = "indexing"
        db.commit()

    # No database connection is held during the slow part.
    with open_github() as github:
        contents = read_archive(github.download(snapshot))
    rows = [_build_rows(repository_id, source) for source in contents.files]
    if sum(len(chunks) for _, chunks in rows) > limits.MAX_CHUNKS:
        raise IngestError(f"Repository has too much code (limit: {limits.MAX_CHUNKS} chunks).")

    # One transaction: readers see the old state or the complete result, never half.
    with Session(get_engine()) as db, db.begin():
        db.execute(delete(File).where(File.repository_id == repository_id))
        db.add_all([file for file, _ in rows])
        db.flush()  # gives each file its id
        for file, chunks in rows:
            for chunk in chunks:
                chunk.file_id = file.id
            db.add_all(chunks)
        repo = db.get_one(Repository, repository_id)
        repo.status = "ready"
        repo.error = None
        repo.skipped_files = contents.skipped


def _build_rows(repository_id: int, source: SourceFile) -> tuple[File, list[Chunk]]:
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
        )
        for chunk in chunk_python(source.content)
    ]
    return file, chunks


def _set_status(repository_id: int, status: str, error: str) -> None:
    with Session(get_engine()) as db, db.begin():
        db.execute(
            update(Repository)
            .where(Repository.id == repository_id)
            .values(status=status, error=error)
        )
