"""Reads source files out of a downloaded archive.

Nothing is unpacked to disk, so an entry named '../../etc/passwd' or a link to
another file has nowhere to go. Nothing is imported or run.
"""

import gzip
import io
import tarfile
import zlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.ingest import limits
from app.ingest.errors import IngestError

LANGUAGES = {
    ".py": "python",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".h": "cpp",
    ".hh": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
}

# Usually other people's code. Indexing it would drown out the project's own.
SKIPPED_FOLDERS = frozenset(
    {
        ".git",
        ".tox",
        ".venv",
        "__pycache__",
        "node_modules",
        "site-packages",
        "third_party",
        "vendor",
        "venv",
    }
)


@dataclass(frozen=True)
class SourceFile:
    path: str
    language: str
    content: str


@dataclass(frozen=True)
class ArchiveContents:
    files: list[SourceFile]
    skipped: int  # source files left out: too large, or not readable as text


class _CappedReader(io.RawIOBase):
    """Passes data through, but stops once too much has been unpacked."""

    def __init__(self, source: gzip.GzipFile):
        self._source = source
        self._remaining = limits.MAX_UNPACKED_BYTES

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        data = self._source.read(min(size, self._remaining + 1) if size >= 0 else 64 * 1024)
        self._remaining -= len(data)
        if self._remaining < 0:
            raise IngestError("Repository is too large once unpacked.")
        return data


def read_archive(data: bytes) -> ArchiveContents:
    files: list[SourceFile] = []
    skipped = 0
    total = 0
    try:
        with (
            gzip.GzipFile(fileobj=io.BytesIO(data)) as unzipped,
            # 'r|' reads front to back once, so nothing is held but the current entry.
            tarfile.open(fileobj=_CappedReader(unzipped), mode="r|") as archive,
        ):
            for count, entry in enumerate(archive, start=1):
                if count > limits.MAX_ARCHIVE_ENTRIES:
                    raise IngestError("Repository has too many files.")
                path = _clean_path(entry.name)
                # Regular files only: no links, devices or sparse files.
                if path is None or not entry.isreg() or entry.issparse():
                    continue
                if entry.size > limits.MAX_FILE_BYTES:
                    skipped += 1
                    continue
                content = _decode(archive.extractfile(entry).read())
                if content is None:
                    skipped += 1
                    continue
                if not content.strip():
                    continue

                total += entry.size
                files.append(SourceFile(path, LANGUAGES[PurePosixPath(path).suffix], content))
                if len(files) > limits.MAX_FILES:
                    raise IngestError(
                        f"Repository has too many source files (limit: {limits.MAX_FILES})."
                    )
                if total > limits.MAX_TOTAL_SOURCE_BYTES:
                    raise IngestError("Repository has too much source code.")
    except (tarfile.TarError, EOFError, OSError, ValueError, zlib.error) as exc:
        raise IngestError("The repository archive could not be read.") from exc

    if not files:
        raise IngestError("No Python or C++ files were found in this repository.")
    return ArchiveContents(files, skipped)


def _clean_path(name: str) -> str | None:
    """Drop GitHub's 'repo-commit/' prefix. None means the entry isn't wanted."""
    if len(name) > limits.MAX_PATH_LENGTH or not name.isprintable() or "\\" in name:
        return None
    parts = name.split("/")[1:]
    if not parts or any(part in ("", ".", "..") for part in parts):
        return None
    if SKIPPED_FOLDERS.intersection(parts[:-1]):
        return None
    if PurePosixPath(parts[-1]).suffix not in LANGUAGES:
        return None
    return "/".join(parts)


def _decode(raw: bytes) -> str | None:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    # Postgres can't store NUL, and real source code never contains it.
    return None if "\0" in text else text.replace("\r\n", "\n")
