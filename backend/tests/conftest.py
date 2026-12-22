"""Tests run against a real Postgres, given by TEST_DATABASE_URL.

They wipe that database, so it is never read from backend/.env: a test run
can't touch the development data by accident.
"""

import os

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
# Set before any app code runs. Environment variables win over backend/.env.
os.environ["DATABASE_URL"] = TEST_URL or "postgresql://unused:unused@127.0.0.1:1/unused"
# Never spend the real key's free allowance, even if a test forgets to use a fake.
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["EMBEDDING_MODEL"] = "gemini-embedding-2"

from pathlib import Path  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import accounts, embeddings, llm  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.ingest import service  # noqa: E402
from app.main import app  # noqa: E402
from tests.helpers import FakeEmbedder, FakeModel  # noqa: E402


@pytest.fixture
def visitor() -> TestClient:
    """A browser that isn't logged in. HTTPS, because the login cookie requires it."""
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def sign_up(migrated, monkeypatch):
    """Creates accounts, and returns a logged-in browser for each."""
    monkeypatch.setattr(accounts, "N", 2)  # fast hashes; test_accounts checks the real ones

    def create(email: str) -> TestClient:
        browser = TestClient(app, base_url="https://testserver")
        body = {"email": email, "password": "long enough"}
        assert browser.post("/api/auth/signup", json=body).status_code == 201
        return browser

    yield create
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE users, usage_counters CASCADE"))


@pytest.fixture
def client(sign_up) -> TestClient:
    return sign_up("client@example.com")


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


@pytest.fixture
def fake_embedder(monkeypatch) -> FakeEmbedder:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "open_embedder", lambda: fake)
    monkeypatch.setattr(service, "open_embedder", lambda: fake)
    return fake


@pytest.fixture
def clean_repositories(migrated):
    """For tests of code that commits, which the 'db' fixture can't roll back."""
    yield
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE repositories CASCADE"))


@pytest.fixture
def use_model(monkeypatch):
    def use(*pieces) -> FakeModel:
        model = FakeModel(*pieces)
        monkeypatch.setattr(llm, "open_answer_model", lambda: model)
        return model

    return use
