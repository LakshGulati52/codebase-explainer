"""Tests run against a real Postgres, given by TEST_DATABASE_URL.

They wipe that database, so it is never read from backend/.env: a test run
can't touch the development data by accident.
"""

import os

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
# Set before any app code runs. Environment variables win over backend/.env.
os.environ["DATABASE_URL"] = TEST_URL or "postgresql://unused:unused@127.0.0.1:1/unused"

from pathlib import Path  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(scope="session")
def migrated(alembic_config: Config) -> Config:
    """Rebuild the schema from scratch, which also tests upgrade and downgrade."""
    if not TEST_URL:
        if os.environ.get("CI"):
            pytest.fail("TEST_DATABASE_URL must be set in CI")
        pytest.skip("TEST_DATABASE_URL is not set")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    return alembic_config


@pytest.fixture
def db(migrated: Config):
    """A session whose changes are rolled back after each test."""
    with get_engine().connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()
