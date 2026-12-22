"""Stand-ins for GitHub and the embedding service."""

import hashlib
import io
import tarfile

from app.db import get_engine
from app.ingest.chunking import split_words
from app.models import EMBEDDING_DIMENSIONS

SHA = "a" * 40


def make_archive(
    files: dict[str, str | bytes], extra: list[tarfile.TarInfo] | None = None
) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            raw = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(f"demo-{SHA}/{path}")
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
        for info in extra or []:
            archive.addfile(info)
    return buffer.getvalue()


class FakeEmbedder:
    """Texts that share words get similar vectors. Free, offline and repeatable."""

    model = "gemini-embedding-2"

    def __init__(self):
        self.embedded: list[str] = []
        self.fail_after: int | None = None  # number of batches that work first
        self.error: Exception = RuntimeError("not set")

    def embed_documents(self, texts):
        if self.fail_after is not None:
            if self.fail_after == 0:
                raise self.error
            self.fail_after -= 1
        self.embedded += texts
        return [self.vector(text) for text in texts]

    def embed_query(self, query):
        if self.fail_after is not None:
            raise self.error
        return self.vector(query)

    def close(self):
        pass

    @staticmethod
    def vector(text: str) -> list[float]:
        values = [0.0] * EMBEDDING_DIMENSIONS
        for word in split_words(text).lower().split():
            values[int(hashlib.sha256(word.encode()).hexdigest(), 16) % len(values)] += 1
        return values


class FakeModel:
    def __init__(self, *pieces):
        self.pieces = pieces
        self.prompts = []
        self.connections_in_use = None

    def stream(self, instructions, prompt):
        self.prompts.append(prompt)
        self.connections_in_use = get_engine().pool.checkedout()
        for piece in self.pieces:
            if isinstance(piece, Exception):
                raise piece
            yield piece
