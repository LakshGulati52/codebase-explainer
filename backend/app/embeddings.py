"""Turns text into vectors, so code can be found by meaning.

The rest of the app only uses the Embedder interface. Changing provider means
writing one class here. Changing model means re-indexing, because vectors from
different models can't be compared.
"""

import logging
import time
from collections.abc import Iterator, Sequence
from typing import Protocol

import httpx2

from app.config import get_settings
from app.models import EMBEDDING_DIMENSIONS

logger = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta"
MAX_BATCH_TEXTS = 100
MAX_BATCH_CHARS = 40_000  # keeps one request well inside a tokens-per-minute limit
MAX_TEXT_CHARS = 7_000  # the model reads at most 8,192 tokens


class EmbeddingError(Exception):
    """Message is safe to show to users."""


class DailyLimitReached(EmbeddingError):
    pass


class Embedder(Protocol):
    model: str

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...

    def close(self) -> None: ...


def document_text(path: str, symbol: str | None, content: str) -> str:
    """What gets embedded for a chunk. The path and name add context the code may lack."""
    title = f"{path} {symbol}" if symbol else path
    return f"title: {title} | text: {content}"[:MAX_TEXT_CHARS]


def batches(texts: Sequence[str]) -> Iterator[slice]:
    """Group neighbouring texts without passing either batch limit."""
    start = size = 0
    for index, text in enumerate(texts):
        full = index - start == MAX_BATCH_TEXTS or size + len(text) > MAX_BATCH_CHARS
        if index > start and full:
            yield slice(start, index)
            start, size = index, 0
        size += len(text)
    if start < len(texts):
        yield slice(start, len(texts))


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str,
        transport: httpx2.BaseTransport | None = None,
        sleep=time.sleep,
    ):
        self.model = model
        self._sleep = sleep
        self._client = httpx2.Client(
            timeout=60,
            # In a header, not the address: addresses end up in logs.
            headers={"x-goog-api-key": api_key},
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, attempts=6, longest_wait=70)

    def embed_query(self, query: str) -> list[float]:
        # This model takes its task as a text prefix. Someone is waiting, so give up early.
        text = f"task: code retrieval | query: {query}"
        return self._embed([text], attempts=2, longest_wait=2)[0]

    def _embed(self, texts: Sequence[str], attempts: int, longest_wait: float) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": EMBEDDING_DIMENSIONS,
                }
                for text in texts
            ]
        }
        for attempt in range(1, attempts + 1):
            wait = 2.0**attempt
            try:
                response = self._client.post(
                    f"{API}/models/{self.model}:batchEmbedContents", json=body
                )
            except httpx2.HTTPError as exc:
                logger.warning("Embedding request failed: %s", type(exc).__name__)
            else:
                if response.status_code == 200:
                    return _read_vectors(response, len(texts))
                if response.status_code == 429:
                    daily, suggested = _read_limit(response)
                    if daily:
                        raise DailyLimitReached(
                            "Today's free embedding limit is used up. Finished work is saved, "
                            "so submitting the repository again tomorrow continues from here."
                        )
                    wait = max(wait, suggested)
                elif response.status_code < 500:
                    # Our mistake or a bad key. Trying again can't help.
                    logger.error("Embedding request rejected: HTTP %s", response.status_code)
                    raise EmbeddingError("The embedding service rejected the request.")
                logger.warning("Embedding service sent HTTP %s", response.status_code)
            if attempt == attempts or wait > longest_wait:
                break
            self._sleep(wait)
        raise EmbeddingError("The embedding service is busy. Try again in a few minutes.")


def _read_vectors(response: httpx2.Response, expected: int) -> list[list[float]]:
    vectors = [item["values"] for item in response.json()["embeddings"]]
    # Never store a vector against the wrong chunk.
    if len(vectors) != expected or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
        raise EmbeddingError("The embedding service sent an unexpected reply.")
    return vectors


def _read_limit(response: httpx2.Response) -> tuple[bool, float]:
    """Is it a daily limit, and how many seconds does Google ask us to wait?"""
    daily, wait = False, 0.0
    try:
        details = response.json()["error"].get("details", [])
    except (ValueError, KeyError):
        details = []
    for detail in details:
        for violation in detail.get("violations", []):
            quota = violation.get("quotaId", "")
            logger.warning("Limit reached: %s (%s)", quota, violation.get("quotaValue"))
            daily = daily or "PerDay" in quota
        if "retryDelay" in detail:
            wait = float(detail["retryDelay"].removesuffix("s")) + 1
    return daily, wait


def open_embedder() -> Embedder:
    settings = get_settings()
    if settings.gemini_api_key is None:
        raise EmbeddingError("The server has no embedding key set up.")
    return GeminiEmbedder(settings.gemini_api_key.get_secret_value(), settings.embedding_model)
