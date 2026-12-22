import pytest
from sqlalchemy.orm import Session

from app.db import get_engine
from app.embeddings import EmbeddingError
from app.ingest.archive import SourceFile
from app.ingest.service import _build_rows
from app.models import Repository
from app.search import merge_rankings, search

FILES = {
    "auth.py": '''\
def login(user, password):
    """Check the password and start a session."""
    return start_session(user)


def hashPassword(password):
    return scrypt(password)
''',
    "views.py": """\
def index(user):
    return render(user)


def profile(user):
    return render(user, user, user)
""",
}


def add_repository(db, embedder, name="demo", files=FILES) -> Repository:
    repo = Repository(
        owner="octo", name=name, commit_sha="x", status="ready", embedding_model=embedder.model
    )
    db.add(repo)
    db.flush()
    for path, content in files.items():
        file, chunks = _build_rows(repo.id, SourceFile(path, "python", content), embedder.model)
        db.add(file)
        db.flush()
        for chunk in chunks:
            chunk.file_id = file.id
            chunk.embedding = embedder.vector(f"{chunk.symbol} {chunk.content}")
        db.add_all(chunks)
    db.flush()
    return repo


def saved_repository(embedder) -> int:
    """Committed, for tests that go through the API."""
    with Session(get_engine()) as db:
        repo_id = add_repository(db, embedder).id
        db.commit()
        return repo_id


@pytest.fixture
def repo(db, fake_embedder):
    return add_repository(db, fake_embedder)


def symbols(db, repo, query, mode="keyword", **options) -> list[str]:
    return [result.chunk.symbol for result in search(db, repo, query, mode, **options)[1]]


def test_keyword_finds_part_of_a_name(db, repo):
    assert symbols(db, repo, "hash") == ["hashPassword"]


def test_rare_words_count_for_more(db, repo):
    # 'user' is nearly everywhere, 'session' is only in login().
    assert symbols(db, repo, "user session")[0] == "login"


def test_question_words_are_ignored(db, repo):
    assert symbols(db, repo, "how does the scrypt work and where is it?") == ["hashPassword"]


def test_a_question_made_only_of_common_words_still_searches(db, repo):
    assert symbols(db, repo, "what is this") == []


@pytest.mark.parametrize(
    "query",
    ["' OR 1=1 --", "a & | ! <-> b", "\\", "'''", "session:*", "( session", "🙂", "   ", "%s :x"],
)
def test_special_characters_are_harmless(db, repo, query):
    for mode in ("keyword", "hybrid"):
        search(db, repo, query, mode)


def test_vector_search_ranks_by_similarity(db, repo):
    assert symbols(db, repo, "scrypt password", "vector")[0] == "hashPassword"


def test_hybrid_reports_both_positions(db, repo):
    mode, results = search(db, repo, "scrypt password")
    assert mode == "hybrid"
    assert results[0].chunk.symbol == "hashPassword"
    assert results[0].path == "auth.py"
    assert results[0].ranks == {"vector": 1, "keyword": 1}


def test_never_returns_another_repositorys_code(db, repo, fake_embedder):
    other = add_repository(db, fake_embedder, "other", {"secret.py": "def session(): pass\n"})
    for mode in ("keyword", "vector", "hybrid"):
        assert {r.path for r in search(db, other, "session user", mode, 20)[1]} == {"secret.py"}
        assert "secret.py" not in {r.path for r in search(db, repo, "session user", mode, 20)[1]}


def test_limit(db, repo):
    assert len(symbols(db, repo, "user", limit=2)) == 2


def test_hybrid_falls_back_to_keywords(db, repo, fake_embedder):
    fake_embedder.fail_after, fake_embedder.error = 0, EmbeddingError("busy")
    mode, results = search(db, repo, "scrypt")
    assert mode == "keyword"
    assert [r.chunk.symbol for r in results] == ["hashPassword"]
    with pytest.raises(EmbeddingError):
        search(db, repo, "scrypt", "vector")


def test_vectors_from_another_model_are_not_compared(db, repo):
    repo.embedding_model = "older-model"
    with pytest.raises(EmbeddingError, match="indexed again"):
        search(db, repo, "scrypt", "vector")


def test_merge_prefers_results_both_searches_like():
    scores = merge_rankings([[1, 2, 3], [4, 2, 5]])
    assert max(scores, key=scores.get) == 2
    assert scores[1] == pytest.approx(1 / 61)
    assert scores[2] == pytest.approx(2 / 62)


def test_search_endpoint(client, clean_repositories, fake_embedder):

    repo_id = saved_repository(fake_embedder)
    url = f"/api/repositories/{repo_id}/search"
    body = client.post(url, json={"query": "scrypt\0", "limit": 1}).json()
    assert body["mode"] == "hybrid"
    [hit] = body["results"]
    assert (hit["path"], hit["symbol"], hit["start_line"], hit["end_line"]) == (
        "auth.py",
        "hashPassword",
        6,
        7,
    )
    assert client.post(url, json={"query": ""}).status_code == 422
    assert client.post(url, json={"query": "x", "limit": 1000}).status_code == 422
    missing = client.post("/api/repositories/999999/search", json={"query": "x"})
    assert missing.status_code == 404

    with Session(get_engine()) as db:
        db.get(Repository, repo_id).status = "indexing"
        db.commit()
    assert client.post(url, json={"query": "x"}).status_code == 409

    fake_embedder.fail_after, fake_embedder.error = 0, EmbeddingError("busy")
    with Session(get_engine()) as db:
        db.get(Repository, repo_id).status = "ready"
        db.commit()
    assert client.post(url, json={"query": "x", "mode": "vector"}).status_code == 503
