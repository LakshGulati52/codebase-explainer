from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app import usage
from app.accounts import CurrentUser
from app.db import Db
from app.embeddings import EmbeddingError
from app.ingest import service
from app.ingest.errors import IngestError
from app.ingest.github import parse_repo_url
from app.models import Chunk, File, Repository
from app.search import Mode, search

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


class RepositoryRequest(BaseModel):
    url: str = Field(max_length=300)


class RepositoryStatus(BaseModel):
    id: int
    owner: str
    name: str
    commit_sha: str
    status: str
    error: str | None
    files: int
    chunks: int
    embedded_chunks: int  # reaches 'chunks' when indexing is done
    skipped_files: int
    created_at: datetime


@router.post("", status_code=202)
def add_repository(
    request: RepositoryRequest,
    background: BackgroundTasks,
    response: Response,
    user: CurrentUser,
    db: Db,
) -> RepositoryStatus:
    """Start indexing and reply at once. The page then polls the status below."""
    try:
        owner, name = parse_repo_url(request.url)
        usage.spend(db, usage.REPOSITORIES, user.id)
        with service.open_github() as github:
            snapshot = github.resolve(owner, name)
        repo, must_start = service.queue_repository(db, snapshot)
    except IngestError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    if must_start:
        background.add_task(service.index_repository, repo.id)
    elif repo.status == "ready":
        response.status_code = 200
    return _describe(db, repo)


class ReadyRepository(BaseModel):
    id: int
    owner: str
    name: str
    commit_sha: str


@router.get("")
def list_repositories(user: CurrentUser, db: Db) -> list[ReadyRepository]:
    """Repositories that can be asked about at once, whoever added them. All are public."""
    newest_commit = (
        select(Repository)
        .where(Repository.status == "ready")
        .ext(distinct_on(Repository.owner, Repository.name))
        .order_by(Repository.owner, Repository.name, Repository.id.desc())
        .limit(50)
    )
    return [
        ReadyRepository(id=r.id, owner=r.owner, name=r.name, commit_sha=r.commit_sha)
        for r in db.scalars(newest_commit)
    ]


RepositoryId = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/{repository_id}")
def get_repository(repository_id: RepositoryId, user: CurrentUser, db: Db) -> RepositoryStatus:
    service.fail_stale_jobs(db)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    return _describe(db, repo)


class FileContent(BaseModel):
    path: str
    language: str
    content: str


@router.get("/{repository_id}/file")
def get_file(
    repository_id: RepositoryId,
    path: Annotated[str, Query(max_length=1000)],
    user: CurrentUser,
    db: Db,
) -> FileContent:
    """The file exactly as it was indexed, so cited line numbers always match."""
    query = select(File).where(File.repository_id == repository_id, File.path == path)
    # Postgres refuses text containing NUL, and no stored path has one.
    file = None if "\0" in path else db.scalar(query)
    if file is None:
        raise HTTPException(404, "File not found")
    return FileContent(path=file.path, language=file.language, content=file.content)


def ready_repository(db: Session, repository_id: int) -> Repository:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    if repo.status != "ready":
        raise HTTPException(409, "This repository is not ready to search yet.")
    return repo


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    mode: Mode = "hybrid"
    limit: int = Field(default=8, ge=1, le=20)


class SearchHit(BaseModel):
    path: str
    kind: str
    symbol: str | None
    start_line: int
    end_line: int
    content: str
    score: float
    ranks: dict[str, int]


class SearchResponse(BaseModel):
    mode: Mode  # 'keyword' if hybrid was asked for but embeddings were unavailable
    results: list[SearchHit]


@router.post("/{repository_id}/search")
def search_repository(
    repository_id: RepositoryId, request: SearchRequest, user: CurrentUser, db: Db
) -> SearchResponse:
    repo = ready_repository(db, repository_id)
    # A search embeds the question, so it uses the same allowance as asking one.
    usage.spend(db, usage.QUESTIONS, user.id)
    usage.spend(db, usage.ALL_QUESTIONS)
    # Postgres can't store NUL, so no chunk can contain it.
    query = request.query.replace("\0", " ")
    try:
        mode, results = search(db, repo, query, request.mode, request.limit)
    except EmbeddingError as exc:
        raise HTTPException(503, str(exc)) from exc
    return SearchResponse(
        mode=mode,
        results=[
            SearchHit(
                path=result.path,
                kind=result.chunk.kind,
                symbol=result.chunk.symbol,
                start_line=result.chunk.start_line,
                end_line=result.chunk.end_line,
                content=result.chunk.content,
                score=result.score,
                ranks=result.ranks,
            )
            for result in results
        ],
    )


def _describe(db: Session, repo: Repository) -> RepositoryStatus:
    def count(table: type[File] | type[Chunk], *conditions) -> int:
        query = select(func.count()).select_from(table)
        return db.scalar(query.where(table.repository_id == repo.id, *conditions)) or 0

    return RepositoryStatus(
        id=repo.id,
        owner=repo.owner,
        name=repo.name,
        commit_sha=repo.commit_sha,
        status=repo.status,
        error=repo.error,
        files=count(File),
        chunks=count(Chunk),
        embedded_chunks=count(Chunk, Chunk.embedding.is_not(None)),
        skipped_files=repo.skipped_files,
        created_at=repo.created_at,
    )
