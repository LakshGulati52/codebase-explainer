import pytest
from alembic import command
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import EMBEDDING_DIMENSIONS, Chunk, File, Repository, User


def unit_vector(position: int) -> list[float]:
    return [1.0 if i == position else 0.0 for i in range(EMBEDDING_DIMENSIONS)]


def add_chunk(db, **overrides) -> Chunk:
    repo = Repository(owner="octo", name="demo", commit_sha="abc123")
    db.add(repo)
    db.flush()
    file = File(repository_id=repo.id, path="a.py", language="python", content="x = 1\n")
    db.add(file)
    db.flush()
    values = {
        "repository_id": repo.id,
        "file_id": file.id,
        "kind": "function",
        "symbol": "getUser",
        "start_line": 1,
        "end_line": 1,
        "content": "def getUser(): ...",
        "search_text": "def getUser get user",
    }
    chunk = Chunk(**values | overrides)
    db.add(chunk)
    db.flush()
    return chunk


def test_migrations_match_models(migrated):
    """Fails if someone edits models.py and forgets to write a migration."""
    command.check(migrated)


def test_keyword_column_is_filled_by_postgres(db):
    chunk = add_chunk(db)
    query = func.websearch_to_tsquery("simple", "user")
    found = db.scalars(select(Chunk).where(Chunk.search_vector.op("@@")(query))).all()
    assert found == [chunk]


def test_vector_distance(db):
    add_chunk(db, embedding=unit_vector(0))
    distance = Chunk.embedding.cosine_distance
    assert db.scalar(select(distance(unit_vector(0)))) == pytest.approx(0)
    assert db.scalar(select(distance(unit_vector(1)))) == pytest.approx(1)


def test_deleting_a_repository_deletes_its_chunks(db):
    chunk = add_chunk(db)
    db.delete(db.get(Repository, chunk.repository_id))
    db.flush()
    assert db.scalar(select(func.count()).select_from(Chunk)) == 0


def test_impossible_line_range_is_rejected(db):
    with pytest.raises(IntegrityError):
        add_chunk(db, start_line=9, end_line=3)


def test_email_must_be_lowercase(db):
    db.add(User(email="Someone@Example.com", password_hash="x"))
    with pytest.raises(IntegrityError):
        db.flush()
