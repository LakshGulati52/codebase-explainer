"""Saved conversations. Every function takes the user's id, so nobody can reach another's."""

import re
from collections.abc import Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.citations import Source
from app.models import Chat, Chunk, File, Message

TITLE_LENGTH = 80
REMEMBERED_MESSAGES = 6  # the last three questions and their answers
REUSED_SOURCES = 4


def find_chat(db: Session, user_id: int, chat_id: int) -> Chat | None:
    """None if it doesn't exist or belongs to someone else. Callers can't tell which."""
    return db.scalar(select(Chat).where(Chat.id == chat_id, Chat.user_id == user_id))


def recent_messages(db: Session, chat: Chat) -> list[Message]:
    newest_first = (
        select(Message)
        .where(Message.chat_id == chat.id)
        .order_by(Message.id.desc())
        .limit(REMEMBERED_MESSAGES)
    )
    return list(db.scalars(newest_first))[::-1]


def cited_sources(db: Session, chat: Chat, messages: Sequence[Message]) -> list[Source]:
    """The code cited in the last answer.

    A follow-up such as "how does that work?" has nothing to search for. What it is
    about is almost always the code that the last answer cited.
    """
    citations = messages[-1].citations[:REUSED_SOURCES] if messages else []
    if not citations:
        return []
    rows = db.execute(
        select(File.path, Chunk)
        .join(File, File.id == Chunk.file_id)
        .where(
            Chunk.repository_id == chat.repository_id,
            or_(
                *(
                    and_(
                        File.path == citation["path"],
                        Chunk.start_line <= citation["start_line"],
                        Chunk.end_line >= citation["end_line"],
                    )
                    for citation in citations
                )
            ),
        )
        .order_by(Chunk.id)
    )
    return [
        Source(path, chunk.symbol, chunk.start_line, chunk.end_line, chunk.content)
        for path, chunk in rows
    ]


def save_exchange(
    db: Session,
    user_id: int,
    repository_id: int,
    chat_id: int | None,
    question: str,
    answer: str,
    citations: list[dict],
) -> int | None:
    """Save a question and its answer together. Returns the chat's id.

    A new chat is created here and not earlier, so a failed first answer leaves no
    empty chat behind. Returns None if the chat was deleted in the meantime.
    """
    if chat_id is None:
        title = re.sub(r"\s+", " ", question).strip()[:TITLE_LENGTH] or "Untitled"
        chat = Chat(user_id=user_id, repository_id=repository_id, title=title)
        db.add(chat)
        db.flush()
    else:
        # The lock stops the chat from being deleted between this check and the save.
        chat = db.scalar(
            select(Chat).where(Chat.id == chat_id, Chat.user_id == user_id).with_for_update()
        )
        if chat is None:
            return None
    chat_id = chat.id
    db.add(Message(chat_id=chat_id, role="user", content=question))
    db.flush()  # keeps the question's id below the answer's
    db.add(Message(chat_id=chat_id, role="assistant", content=answer, citations=citations))
    db.commit()
    return chat_id
