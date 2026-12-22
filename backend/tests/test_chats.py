import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import usage
from app.db import get_engine
from app.llm import AnswerError
from app.models import Chat, Message, UsageCounter
from tests.test_search import add_repository, saved_repository


@pytest.fixture
def repo_id(clean_repositories, fake_embedder) -> int:
    return saved_repository(fake_embedder)


def ask(browser, repo_id: int, question: str, chat_id: int | None = None) -> dict:
    """Returns the last event of the answer."""
    body = {"question": question, "chat_id": chat_id}
    response = browser.post(f"/api/repositories/{repo_id}/ask", json=body)
    assert response.status_code == 200, response.text
    return json.loads(response.text.strip().split("\n\n")[-1][6:])


def test_chat_is_saved_and_continued(client, repo_id, use_model):
    model = use_model("Hashed with scrypt [S1:7].")
    chat_id = ask(client, repo_id, "How is  scrypt\nused?")["chat_id"]
    assert "Earlier question" not in model.prompts[0]
    assert ask(client, repo_id, "Why?", chat_id)["chat_id"] == chat_id
    assert "Earlier question: How is  scrypt" in model.prompts[1]
    assert "> Hashed with scrypt ." in model.prompts[1]
    assert model.connections_in_use == 0

    chat = client.get(f"/api/chats/{chat_id}").json()
    assert chat["title"] == "How is scrypt used?"
    assert (chat["owner"], chat["repository_id"]) == ("octo", repo_id)
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"] * 2
    saved = chat["messages"][1]
    assert saved["content"] == "Hashed with scrypt [[cite:1]]."
    assert (saved["citations"][0]["path"], saved["citations"][0]["start_line"]) == ("auth.py", 7)


def test_follow_up_sees_the_code_cited_before(client, repo_id, use_model, monkeypatch):
    model = use_model("See [S1:7].")
    chat_id = ask(client, repo_id, "scrypt")["chat_id"]
    # A follow-up whose own search finds nothing at all.
    monkeypatch.setattr("app.routes.answers.search", lambda *_: ("hybrid", []))
    ask(client, repo_id, "Why is that?", chat_id)
    assert "7|     return scrypt(password)" in model.prompts[1]
    assert model.prompts[1].count("<source ") == 1


def test_only_the_last_three_exchanges_are_remembered(client, repo_id, use_model):
    model = use_model("ok")
    chat_id = ask(client, repo_id, "question 0")["chat_id"]
    for number in range(1, 5):
        ask(client, repo_id, f"question {number}", chat_id)
    prompt = model.prompts[-1]
    assert "question 0" not in prompt
    order = [prompt.index(f"question {n}") for n in (1, 2, 3, 4)]
    assert order == sorted(order)


def test_failed_answer_leaves_nothing_behind(client, repo_id, use_model):
    use_model("Half ", AnswerError("busy"))
    assert ask(client, repo_id, "x")["type"] == "error"
    assert client.get("/api/chats").json() == []


def test_chats_are_private(client, sign_up, repo_id, use_model):
    use_model("ok")
    chat_id = ask(client, repo_id, "secret plans")["chat_id"]
    mallory = sign_up("mallory@example.com")
    assert mallory.get("/api/chats").json() == []
    missing = mallory.get("/api/chats/999999")
    for reply in (
        mallory.get(f"/api/chats/{chat_id}"),
        mallory.delete(f"/api/chats/{chat_id}"),
        mallory.post(
            f"/api/repositories/{repo_id}/ask", json={"question": "x", "chat_id": chat_id}
        ),
    ):
        assert (reply.status_code, reply.json()) == (404, missing.json())
    assert len(client.get(f"/api/chats/{chat_id}").json()["messages"]) == 2


def test_chat_belongs_to_one_repository(client, repo_id, use_model, fake_embedder):
    use_model("ok")
    chat_id = ask(client, repo_id, "x")["chat_id"]
    with Session(get_engine()) as db:
        other = add_repository(db, fake_embedder, "other").id
        db.commit()
    body = {"question": "x", "chat_id": chat_id}
    assert client.post(f"/api/repositories/{other}/ask", json=body).status_code == 404


def test_list_is_ordered_by_last_use(client, repo_id, use_model):
    use_model("ok")
    first = ask(client, repo_id, "first")["chat_id"]
    second = ask(client, repo_id, "second")["chat_id"]
    ask(client, repo_id, "again", first)
    assert [c["id"] for c in client.get("/api/chats").json()] == [first, second]


def test_delete(client, repo_id, use_model):
    use_model("ok")
    chat_id = ask(client, repo_id, "x")["chat_id"]
    assert client.delete(f"/api/chats/{chat_id}").status_code == 204
    assert client.get(f"/api/chats/{chat_id}").status_code == 404
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0


def test_chat_deleted_while_answering(client, repo_id, use_model, monkeypatch):
    model = use_model("ok")
    chat_id = ask(client, repo_id, "x")["chat_id"]

    def stream(*_):
        with Session(get_engine()) as db:
            db.execute(delete(Chat))
            db.commit()
        yield "The reader still gets this"

    monkeypatch.setattr(model, "stream", stream)
    assert ask(client, repo_id, "y", chat_id) == {"type": "done", "citations": 0, "chat_id": None}


def test_question_limits(client, sign_up, repo_id, use_model, monkeypatch):
    model = use_model("ok")
    day = timedelta(days=1)
    monkeypatch.setattr(usage, "QUESTIONS", usage.Limit("question", 2, day, "Enough."))
    monkeypatch.setattr(usage, "ALL_QUESTIONS", usage.Limit("all-questions", 3, day, "Full."))
    url = f"/api/repositories/{repo_id}/ask"
    codes = [client.post(url, json={"question": "x"}).status_code for _ in range(4)]
    assert codes == [200, 200, 429, 429]
    search = client.post(f"/api/repositories/{repo_id}/search", json={"query": "x"})
    assert search.status_code == 429, "searching must not be a way around the limit"

    # The refused requests above must not have used up everyone's allowance.
    bob = sign_up("bob@example.com")
    assert bob.post(url, json={"question": "x"}).status_code == 200
    full = bob.post(url, json={"question": "x"})
    assert (full.status_code, full.json()["detail"]) == (429, "Full. Try again in 24 hours.")
    assert len(model.prompts) == 3


SMALL = usage.Limit("test", 5, timedelta(hours=1), "Stop.")


def spend_in_own_session() -> bool:
    with Session(get_engine()) as db:
        try:
            usage.spend(db, SMALL, 1)
        except HTTPException:
            return False
        return True


def test_simultaneous_requests_cannot_beat_the_limit(sign_up):
    with ThreadPoolExecutor(5) as pool:
        allowed = list(pool.map(lambda _: spend_in_own_session(), range(20)))
    assert allowed.count(True) == 5


def test_limit_ends_with_its_window(sign_up):
    for _ in range(6):
        spend_in_own_session()
    assert not spend_in_own_session()
    with Session(get_engine()) as db:
        db.execute(update(UsageCounter).values(window_start=func.now() - timedelta(hours=1)))
        db.commit()
    assert spend_in_own_session()
