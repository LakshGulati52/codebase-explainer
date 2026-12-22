import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import usage
from app.accounts import CurrentUser
from app.answers import Exchange, answer
from app.chats import cited_sources, find_chat, recent_messages, save_exchange
from app.citations import Source
from app.db import Db, get_engine
from app.routes.repositories import RepositoryId, ready_repository
from app.search import search

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/repositories", tags=["answers"])

SOURCES_PER_ANSWER = 8


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    # Leave out to start a new chat.
    chat_id: int | None = Field(default=None, ge=1, le=2**63 - 1)


@router.post("/{repository_id}/ask")
def ask(
    repository_id: RepositoryId, body: Question, user: CurrentUser, db: Db
) -> StreamingResponse:
    """Stream the answer as server-sent events, then save it."""
    user_id = user.id
    repo = ready_repository(db, repository_id)
    chat = None
    if body.chat_id is not None:
        chat = find_chat(db, user_id, body.chat_id)
        if chat is None or chat.repository_id != repository_id:
            raise HTTPException(404, "Chat not found")
    usage.spend(db, usage.QUESTIONS, user_id)
    usage.spend(db, usage.ALL_QUESTIONS)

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
    history = []
    if chat:
        messages = recent_messages(db, chat)
        sources += [s for s in cited_sources(db, chat, messages) if s not in sources]
        # Messages are always saved in pairs: a question, then its answer.
        history = [
            Exchange(asked.content, answered.content)
            for asked, answered in zip(messages[::2], messages[1::2], strict=True)
        ]

    def events() -> Iterator[str]:
        yield _event({"type": "start", "search_mode": mode})
        text = ""
        citations = []
        for event in answer(question, sources, history):
            if event["type"] == "text":
                text += event["text"]
            elif event["type"] == "citation":
                citations.append({key: event[key] for key in event if key != "type"})
            elif event["type"] == "done":
                event["chat_id"] = _save(
                    user_id, repository_id, body.chat_id, question, text, citations
                )
            yield _event(event)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # Ask proxies to pass each piece on instead of collecting the whole reply.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _save(
    user_id: int,
    repository_id: int,
    chat_id: int | None,
    question: str,
    text: str,
    citations: list[dict],
) -> int | None:
    """None means the answer wasn't saved. The reader already has it, so don't fail."""
    try:
        with Session(get_engine()) as db:
            return save_exchange(
                db, user_id, repository_id, chat_id, question, text.replace("\0", " "), citations
            )
    except SQLAlchemyError as exc:
        logger.error("Could not save an answer: %s", type(exc).__name__)
        return None


def _event(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"
