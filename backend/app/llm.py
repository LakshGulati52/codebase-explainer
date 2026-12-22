"""Streams text from a language model.

The rest of the app only uses the AnswerModel interface, so another provider
means writing one class here.
"""

import json
import logging
from collections.abc import Iterator
from typing import Protocol

import httpx2

from app.config import get_settings

logger = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta"
MAX_ANSWER_TOKENS = 2_048

BUSY = "The answer service is busy. Try again in a minute."


class AnswerError(Exception):
    """Message is safe to show to users."""


class AnswerModel(Protocol):
    def stream(self, instructions: str, prompt: str) -> Iterator[str]: ...


class GeminiModel:
    def __init__(self, api_key: str, model: str, transport: httpx2.BaseTransport | None = None):
        self._model = model
        self._client = httpx2.Client(
            timeout=httpx2.Timeout(60, connect=10),
            headers={"x-goog-api-key": api_key},
            transport=transport,
        )

    def stream(self, instructions: str, prompt: str) -> Iterator[str]:
        """Yield pieces of the answer. Raises unless the model finished properly."""
        # The model gets no tools, so the worst a hostile repository can do is
        # influence the wording of an answer. It can't make anything happen.
        body = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": MAX_ANSWER_TOKENS},
        }
        url = f"{API}/models/{self._model}:streamGenerateContent"
        finish = None
        try:
            with (
                self._client,
                self._client.stream("POST", url, params={"alt": "sse"}, json=body) as response,
            ):
                if response.status_code != 200:
                    logger.warning("Answer service sent HTTP %s", response.status_code)
                    retryable = response.status_code == 429 or response.status_code >= 500
                    raise AnswerError(BUSY if retryable else "The answer service refused this.")
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    for candidate in json.loads(line[5:]).get("candidates", []):
                        finish = candidate.get("finishReason", finish)
                        for part in candidate.get("content", {}).get("parts", []):
                            # Parts marked 'thought' are the model's notes to itself.
                            if part.get("text") and not part.get("thought"):
                                yield part["text"]
        except (httpx2.HTTPError, ValueError) as exc:
            logger.warning("Answer stream broke: %s", type(exc).__name__)
            raise AnswerError("The connection to the answer service was lost.") from exc

        if finish == "MAX_TOKENS":
            raise AnswerError("The answer was too long and was cut off. Ask something narrower.")
        if finish is None:
            # Seen for real: the stream sometimes just ends, halfway through a sentence.
            logger.warning("Answer stream ended without a finish reason")
            raise AnswerError("The answer was cut off. Ask again to get a complete one.")
        if finish != "STOP":
            logger.warning("Answer ended with %s", finish)
            raise AnswerError("The answer service stopped before finishing.")


def open_answer_model() -> AnswerModel:
    settings = get_settings()
    if settings.gemini_api_key is None:
        raise AnswerError("The server has no answer service set up.")
    return GeminiModel(settings.gemini_api_key.get_secret_value(), settings.answer_model)
