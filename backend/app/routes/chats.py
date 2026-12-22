from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel
from sqlalchemy import func, select

from app.accounts import CurrentUser
from app.chats import find_chat
from app.db import Db
from app.models import Chat, Message, Repository

router = APIRouter(prefix="/api/chats", tags=["chats"])

NEWEST = 100

ChatId = Annotated[int, Path(ge=1, le=2**63 - 1)]


class ChatSummary(BaseModel):
    id: int
    title: str
    repository_id: int
    owner: str
    name: str
    commit_sha: str
    created_at: datetime


class SavedCitation(BaseModel):
    number: int
    path: str
    symbol: str | None
    start_line: int
    end_line: int


class SavedMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    citations: list[SavedCitation]
    created_at: datetime


class FullChat(ChatSummary):
    messages: list[SavedMessage]


@router.get("")
def list_chats(user: CurrentUser, db: Db) -> list[ChatSummary]:
    """The user's chats, most recently used first."""
    last_message = select(func.max(Message.id)).where(Message.chat_id == Chat.id).scalar_subquery()
    rows = db.execute(
        select(Chat, Repository)
        .join(Repository)
        .where(Chat.user_id == user.id)
        .order_by(last_message.desc().nulls_last())
        .limit(NEWEST)
    )
    return [ChatSummary(**_summary(chat, repo)) for chat, repo in rows]


@router.get("/{chat_id}")
def get_chat(chat_id: ChatId, user: CurrentUser, db: Db) -> FullChat:
    chat = find_chat(db, user.id, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    messages = db.scalars(select(Message).where(Message.chat_id == chat.id).order_by(Message.id))
    return FullChat(
        **_summary(chat, db.get_one(Repository, chat.repository_id)),
        messages=[
            SavedMessage(
                role=message.role,
                content=message.content,
                citations=message.citations,
                created_at=message.created_at,
            )
            for message in messages
        ],
    )


@router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: ChatId, user: CurrentUser, db: Db) -> None:
    chat = find_chat(db, user.id, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    db.delete(chat)
    db.commit()


def _summary(chat: Chat, repo: Repository) -> dict:
    return {
        "id": chat.id,
        "title": chat.title,
        "repository_id": repo.id,
        "owner": repo.owner,
        "name": repo.name,
        "commit_sha": repo.commit_sha,
        "created_at": chat.created_at,
    }
