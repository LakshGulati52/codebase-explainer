"""The whole path, from a link to rows in Postgres, with GitHub replaced by a fake."""

import httpx2
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app import embeddings
from app.db import get_engine
from app.ingest import limits, service
from app.ingest.github import GitHub, Snapshot
from app.models import Chunk, File, Repository
from tests.helpers import SHA, make_archive

LINK = {"url": "https://github.com/octo/demo"}


class FakeGitHub:
    archive = make_archive(
        {"app.py": "import os\n\n\ndef getUser():\n    return 1\n", "bad.py": b"\xff"}
    )
    downloads = 0
    connections_in_use = None

    def __call__(self, request):
        if request.url.host == "codeload.github.com":
            self.downloads += 1
            self.connections_in_use = get_engine().pool.checkedout()
            return httpx2.Response(200, content=iter([self.archive]))
        if request.url.path.endswith("/commits"):
            return httpx2.Response(200, json=[{"sha": SHA}])
        return httpx2.Response(
            200, json={"name": "demo", "owner": {"login": "octo"}, "private": False}
        )


@pytest.fixture
def fake_github(clean_repositories, fake_embedder, monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(
        service, "open_github", lambda: GitHub(transport=httpx2.MockTransport(fake))
    )
    return fake


def test_link_becomes_searchable_chunks(client, fake_github):
    response = client.post("/api/repositories", json=LINK)
    assert response.status_code == 202

    # TestClient waits for background tasks, so the job is finished here.
    status = client.get(f"/api/repositories/{response.json()['id']}").json()
    assert status["status"] == "ready"
    assert (status["files"], status["chunks"], status["skipped_files"]) == (1, 2, 1)
    assert status["commit_sha"] == SHA
    assert status["embedded_chunks"] == 2

    with Session(get_engine()) as db:
        query = func.websearch_to_tsquery("simple", "user")
        chunk = db.scalars(select(Chunk).where(Chunk.search_vector.op("@@")(query))).one()
        assert (chunk.symbol, chunk.start_line, chunk.end_line) == ("getUser", 4, 5)


def test_same_commit_is_indexed_once(client, fake_github):
    first = client.post("/api/repositories", json=LINK)
    second = client.post("/api/repositories", json=LINK)
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert fake_github.downloads == 1


def test_failure_is_reported_then_can_be_retried(client, fake_github):
    fake_github.archive = b"garbage"
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert status["status"] == "failed"
    assert "could not be read" in status["error"]

    fake_github.archive = FakeGitHub.archive
    assert client.post("/api/repositories", json=LINK).json()["id"] == repo_id
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert (status["status"], status["error"], status["files"]) == ("ready", None, 1)


def test_unexpected_errors_do_not_leak_details(client, fake_github, monkeypatch):
    def explode(*_):
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(service, "chunk_source", explode)
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert status["status"] == "failed"
    assert "hunter2" not in status["error"]
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(File)) == 0


def test_too_many_chunks(client, fake_github, monkeypatch):
    monkeypatch.setattr(limits, "MAX_CHUNKS", 1)
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    assert "too much code" in client.get(f"/api/repositories/{repo_id}").json()["error"]


def test_interrupted_job_is_marked_failed(client, fake_github):
    with Session(get_engine()) as db:
        repo, started = service.queue_repository(db, Snapshot("octo", "demo", SHA))
        assert started
        assert service.queue_repository(db, Snapshot("octo", "demo", SHA)) == (repo, False)
        db.execute(update(Repository).values(last_active_at=text("now() - interval '1 hour'")))
        db.commit()
        repo_id = repo.id
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert status["status"] == "failed"
    assert "interrupted" in status["error"]


def test_too_many_jobs_at_once(client, fake_github):
    with Session(get_engine()) as db:
        for number in range(limits.MAX_ACTIVE_JOBS):
            service.queue_repository(db, Snapshot("octo", f"other{number}", SHA))
    assert client.post("/api/repositories", json=LINK).status_code == 429


def test_bad_link_and_unknown_id(client, fake_github):
    assert client.post("/api/repositories", json={"url": "http://localhost/a/b"}).status_code == 422
    assert client.get("/api/repositories/999999").status_code == 404
    assert client.get(f"/api/repositories/{2**70}").status_code == 422


def test_retry_continues_after_the_embedding_limit(client, fake_github, fake_embedder, monkeypatch):
    monkeypatch.setattr(embeddings, "MAX_BATCH_TEXTS", 1)
    fake_embedder.fail_after = 1
    fake_embedder.error = embeddings.DailyLimitReached("limit used up")
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert (status["status"], status["error"]) == ("failed", "limit used up")
    assert (status["chunks"], status["embedded_chunks"]) == (2, 1)

    fake_embedder.fail_after = None
    client.post("/api/repositories", json=LINK)
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert (status["status"], status["embedded_chunks"]) == ("ready", 2)
    assert fake_github.downloads == 1
    assert len(fake_embedder.embedded) == 2  # nothing was embedded twice


def test_unchanged_code_is_not_embedded_again(client, fake_github, fake_embedder):
    client.post("/api/repositories", json=LINK)
    assert len(fake_embedder.embedded) == 2
    with Session(get_engine()) as db:
        db.execute(update(Repository).values(commit_sha="b" * 40))
        db.commit()

    fake_github.archive = make_archive(
        {"app.py": "import os\n\n\ndef getUser():\n    return 1\n\n\ndef new():\n    pass\n"}
    )
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    assert client.get(f"/api/repositories/{repo_id}").json()["embedded_chunks"] == 3
    assert len(fake_embedder.embedded) == 3  # only new() was sent


def test_changing_the_model_embeds_again(client, fake_github, fake_embedder):
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    with Session(get_engine()) as db:
        db.execute(update(Repository).values(embedding_model="older-model"))
        db.execute(update(Chunk).values(embedding_key="older-key"))
        db.commit()
    assert client.post("/api/repositories", json=LINK).status_code == 202
    assert client.get(f"/api/repositories/{repo_id}").json()["status"] == "ready"
    assert len(fake_embedder.embedded) == 4


def test_no_database_connection_is_held_while_downloading(client, fake_github):
    """Neon closes connections left idle in a transaction, and we only have five."""
    client.post("/api/repositories", json=LINK)
    assert fake_github.connections_in_use == 0


def test_list_and_file(client, fake_github):
    assert client.get("/api/repositories").json() == []
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    assert [r["id"] for r in client.get("/api/repositories").json()] == [repo_id]

    url = f"/api/repositories/{repo_id}/file"
    file = client.get(url, params={"path": "app.py"}).json()
    assert file["content"].split("\n")[3] == "def getUser():"
    for path in ("missing.py", "../app.py", "a\0"):
        assert client.get(url, params={"path": path}).status_code == 404
    other = client.get("/api/repositories/999999/file", params={"path": "app.py"})
    assert other.status_code == 404


def test_list_shows_only_the_newest_ready_commit(client, fake_github):
    with Session(get_engine()) as db:
        rows = [("b" * 40, "ready"), ("c" * 40, "ready"), ("d" * 40, "failed")]
        for sha, status in rows:
            db.add(Repository(owner="octo", name="demo", commit_sha=sha, status=status))
            db.flush()
        db.commit()
    assert [r["commit_sha"] for r in client.get("/api/repositories").json()] == ["c" * 40]


def test_daily_allowance_pauses_and_then_continues(client, fake_github, fake_embedder, monkeypatch):
    monkeypatch.setattr(service.get_settings(), "daily_chunks", 1)
    repo_id = client.post("/api/repositories", json=LINK).json()["id"]
    status = client.get(f"/api/repositories/{repo_id}").json()
    assert (status["status"], status["embedded_chunks"]) == ("failed", 0)
    assert "tomorrow" in status["error"]

    with get_engine().begin() as connection:
        connection.execute(text("UPDATE usage_counters SET window_start = now() - interval '25h'"))
    monkeypatch.setattr(service.get_settings(), "daily_chunks", 2)
    client.post("/api/repositories", json=LINK)
    assert client.get(f"/api/repositories/{repo_id}").json()["status"] == "ready"
    assert fake_github.downloads == 1
