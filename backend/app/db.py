"""Database engine and per-request sessions."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().sqlalchemy_url,
        # Neon closes idle connections when it sleeps. pre_ping tests a pooled
        # connection before using it and replaces it if it is dead.
        pool_pre_ping=True,
        # Keep stored values, such as password hashes, out of error logs.
        hide_parameters=True,
        pool_size=5,
        max_overflow=0,
        connect_args={"connect_timeout": 10},
    )


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    with Session(get_engine()) as session:
        yield session
