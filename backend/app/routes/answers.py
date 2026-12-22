import json
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.answers import answer
from app.citations import Source
from app.db import Db
from app.routes.repositories import RepositoryId, ready_repository
from app.search import search

router = APIRouter(prefix="/api/repositories", tags=["answers"])

SOURCES_PER_ANSWER = 8


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@router.post("/{repository_id}/ask")
def ask(repository_id: RepositoryId, body: Question, db: Db) -> StreamingResponse:
    """Stream the answer as server-sent events, so the reader sees words at once."""
    repo = ready_repository(db, repository_id)
    question = body.question.replace("\0", " ")
    mode, results = search(db, repo, question, "hybrid", SOURCES_PER_ANSWER)
    # Plain copies: the database connection is released before the slow part starts.
    sources = [
        Source(
            result.path,
            result.chunk.symbol,
            result.chunk.start_line,
            result.chunk.end_line,
            result.chunk.content,
        )
        for result in results
    ]

    def events() -> Iterator[str]:
        yield _event({"type": "start", "search_mode": mode})
        for event in answer(question, sources):
            yield _event(event)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # Ask proxies to pass each piece on instead of collecting the whole reply.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _event(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"
