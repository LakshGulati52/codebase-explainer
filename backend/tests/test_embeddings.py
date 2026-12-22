import json

import httpx2
import pytest

from app import embeddings
from app.embeddings import DailyLimitReached, EmbeddingError, GeminiEmbedder, batches, document_text
from app.models import EMBEDDING_DIMENSIONS


def reply(count: int, size: int = EMBEDDING_DIMENSIONS) -> httpx2.Response:
    return httpx2.Response(200, json={"embeddings": [{"values": [0.1] * size}] * count})


def limit_reply(quota: str, delay: str = "7s") -> httpx2.Response:
    details = [{"violations": [{"quotaId": quota, "quotaValue": "100"}]}, {"retryDelay": delay}]
    return httpx2.Response(429, json={"error": {"details": details}})


def embedder(*replies) -> tuple[GeminiEmbedder, list, list]:
    """An embedder that gets these replies in turn, and logs of its requests and waits."""
    queue, requests, waits = list(replies), [], []

    def handler(request):
        requests.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    transport = httpx2.MockTransport(handler)
    return GeminiEmbedder("the-key", "m", transport, waits.append), requests, waits


def test_request_format():
    client, requests, _ = embedder(reply(1))
    client.embed_query("where is login?")
    assert "the-key" not in str(requests[0].url)
    assert requests[0].headers["x-goog-api-key"] == "the-key"
    [item] = json.loads(requests[0].content)["requests"]
    assert item["content"]["parts"][0]["text"] == "task: code retrieval | query: where is login?"
    assert item["outputDimensionality"] == EMBEDDING_DIMENSIONS


def test_waits_as_long_as_google_asks_then_continues():
    client, _, waits = embedder(limit_reply("RequestsPerMinute", "31.5s"), reply(2))
    assert len(client.embed_documents(["a", "b"])) == 2
    assert waits == [32.5]


def test_daily_limit_stops_at_once():
    client, requests, waits = embedder(limit_reply("RequestsPerDayPerProject"))
    with pytest.raises(DailyLimitReached):
        client.embed_documents(["a"])
    assert len(requests) == 1 and waits == []


def test_network_and_server_errors_are_retried():
    client, _, waits = embedder(
        httpx2.ConnectError("x"), httpx2.Response(503), httpx2.Response(429, text="?"), reply(1)
    )
    client.embed_documents(["a"])
    assert waits == [2, 4, 8]


def test_gives_up_eventually():
    client, requests, _ = embedder(*[httpx2.Response(500)] * 6)
    with pytest.raises(EmbeddingError, match="busy"):
        client.embed_documents(["a"])
    assert len(requests) == 6


def test_a_question_never_waits_long():
    client, requests, waits = embedder(limit_reply("RequestsPerMinute", "40s"))
    with pytest.raises(EmbeddingError):
        client.embed_query("a")
    assert waits == []


def test_rejected_key_is_not_retried_or_shown():
    client, requests, _ = embedder(httpx2.Response(400, text="bad key the-key"))
    with pytest.raises(EmbeddingError) as error:
        client.embed_documents(["a"])
    assert len(requests) == 1
    assert "the-key" not in str(error.value)


@pytest.mark.parametrize("bad", [reply(1), reply(2, size=3)])
def test_wrong_number_or_size_of_vectors_is_refused(bad):
    client, *_ = embedder(bad)
    with pytest.raises(EmbeddingError):
        client.embed_documents(["a", "b"])


def test_batches_respect_both_limits(monkeypatch):
    monkeypatch.setattr(embeddings, "MAX_BATCH_TEXTS", 3)
    monkeypatch.setattr(embeddings, "MAX_BATCH_CHARS", 10)
    texts = ["aa", "aa", "aa", "aa", "aaaaaaaaa", "a" * 50, "a"]
    assert [len(texts[part]) for part in batches(texts)] == [3, 1, 1, 1, 1]
    assert list(batches([])) == []


def test_document_text_is_labelled_and_capped():
    assert document_text("a.py", "f", "x") == "title: a.py f | text: x"
    assert document_text("a.py", None, "x") == "title: a.py | text: x"
    assert len(document_text("a.py", None, "x" * 99_999)) == embeddings.MAX_TEXT_CHARS
