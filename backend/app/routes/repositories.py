from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.ingest import service
from app.ingest.errors import IngestError
from app.ingest.github import parse_repo_url
from app.models import Chunk, File, Repository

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
    skipped_files: int
    created_at: datetime


@router.post("", status_code=202)
def add_repository(
    request: RepositoryRequest,
    background: BackgroundTasks,
    response: Response,
    db: Session = Depends(get_db),
) -> RepositoryStatus:
    """Start indexing and reply at once. The page then polls the status below."""
    try:
        owner, name = parse_repo_url(request.url)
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


@router.get("/{repository_id}")
def get_repository(
    repository_id: Annotated[int, Path(ge=1, le=2**63 - 1)], db: Session = Depends(get_db)
) -> RepositoryStatus:
    service.fail_stale_jobs(db)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    return _describe(db, repo)


def _describe(db: Session, repo: Repository) -> RepositoryStatus:
    def count(table: type[File] | type[Chunk]) -> int:
        query = select(func.count()).select_from(table).where(table.repository_id == repo.id)
        return db.scalar(query) or 0

    return RepositoryStatus(
        id=repo.id,
        owner=repo.owner,
        name=repo.name,
        commit_sha=repo.commit_sha,
        status=repo.status,
        error=repo.error,
        files=count(File),
        chunks=count(Chunk),
        skipped_files=repo.skipped_files,
        created_at=repo.created_at,
    )
