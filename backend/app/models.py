"""Database tables.

users --< sessions
users --< chats --< messages
repositories --< files --< chunks
repositories --< chats
"""

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIMENSIONS = 768


class Base(DeclarativeBase):
    # Predictable constraint names, so later migrations can refer to them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        int: BigInteger,
        str: Text,
        datetime: DateTime(timezone=True),
    }


class User(Base):
    __tablename__ = "users"
    # One account per address: 'A@x.com' and 'a@x.com' must not both exist.
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LoginSession(Base):
    __tablename__ = "sessions"

    # Only a hash of the cookie is stored, so a leaked database can't log anyone in.
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Repository(Base):
    """One indexed snapshot. The same repo at a new commit is a new row."""

    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("owner", "name", "commit_sha", name="uq_repositories_snapshot"),
        CheckConstraint("status IN ('pending', 'indexing', 'ready', 'failed')", name="status"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    owner: Mapped[str]
    name: Mapped[str]
    commit_sha: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="pending")
    error: Mapped[str | None]
    # Vectors from different models can't be compared, so record which one was used.
    embedding_model: Mapped[str | None]
    # Source files left out because they were too large or not readable text.
    skipped_files: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Refreshed while a job runs. Used to notice jobs that died with the server.
    last_active_at: Mapped[datetime] = mapped_column(server_default=func.now())


class File(Base):
    """Full file text, so the code viewer can show cited lines without calling GitHub."""

    __tablename__ = "files"
    __table_args__ = (UniqueConstraint("repository_id", "path", name="uq_files_path"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    repository_id: Mapped[int] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    path: Mapped[str]
    language: Mapped[str]
    content: Mapped[str]


class Chunk(Base):
    """One function, class or leftover block: the unit that search returns."""

    __tablename__ = "chunks"
    __table_args__ = (
        CheckConstraint("start_line >= 1 AND end_line >= start_line", name="line_range"),
        Index("ix_chunks_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    # Also reachable through files, but copied here so search can filter without a join.
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True
    )
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str]
    symbol: Mapped[str | None]
    start_line: Mapped[int]
    end_line: Mapped[int]
    content: Mapped[str]
    # Code plus split-up identifiers ('getUser' -> 'get user'), filled in while indexing.
    search_text: Mapped[str]
    # Postgres keeps this in step with search_text. 'simple' does no stemming and
    # drops no stop words, because in code 'for' and 'is' are meaningful.
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple'::regconfig, search_text)", persisted=True)
    )
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    # Hash of the model and the exact text embedded. Equal keys mean equal vectors, so a
    # new commit can reuse the vectors of code that didn't change.
    embedding_key: Mapped[str | None] = mapped_column(index=True)


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (CheckConstraint("role IN ('user', 'assistant')", name="role"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    role: Mapped[str]
    content: Mapped[str]
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UsageCounter(Base):
    """How often something happened since window_start, such as 'question:42'."""

    __tablename__ = "usage_counters"

    key: Mapped[str] = mapped_column(primary_key=True)
    window_start: Mapped[datetime]
    count: Mapped[int]
