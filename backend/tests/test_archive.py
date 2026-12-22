import gzip
import io
import tarfile

import pytest

from app.ingest import limits
from app.ingest.archive import read_archive
from app.ingest.errors import IngestError
from tests.helpers import SHA, make_archive


def paths(data: bytes) -> list[str]:
    return [file.path for file in read_archive(data).files]


def test_reads_python_files_and_drops_the_top_folder():
    data = make_archive({"src/app.py": "x = 1\n", "README.md": "hi", "logo.png": b"\x89PNG"})
    [file] = read_archive(data).files
    assert (file.path, file.language, file.content) == ("src/app.py", "python", "x = 1\n")


def test_skips_dependencies_and_empty_files():
    data = make_archive(
        {
            "a.py": "x = 1",
            "node_modules/b.py": "x = 1",
            "lib/site-packages/c.py": "x = 1",
            "pkg/__init__.py": "\n",
        }
    )
    assert paths(data) == ["a.py"]


@pytest.mark.parametrize(
    "name", ["../../evil.py", "a/../../evil.py", "/evil.py", "a\\evil.py", "a/\nevil.py", "a//b.py"]
)
def test_suspicious_paths_are_ignored(name):
    assert paths(make_archive({"ok.py": "x = 1", name: "x = 2"})) == ["ok.py"]


def test_links_are_ignored():
    symlink = tarfile.TarInfo(f"demo-{SHA}/passwords.py")
    symlink.type, symlink.linkname = tarfile.SYMTYPE, "/etc/passwd"
    hardlink = tarfile.TarInfo(f"demo-{SHA}/hard.py")
    hardlink.type, hardlink.linkname = tarfile.LNKTYPE, "../../etc/passwd"
    assert paths(make_archive({"ok.py": "x = 1"}, [symlink, hardlink])) == ["ok.py"]


def test_unreadable_and_large_files_are_counted_as_skipped():
    contents = read_archive(
        make_archive(
            {
                "ok.py": "x = 1",
                "latin.py": b"# caf\xe9",
                "nul.py": b"x = '\x00'",
                "big.py": b"#" * (limits.MAX_FILE_BYTES + 1),
            }
        )
    )
    assert [file.path for file in contents.files] == ["ok.py"]
    assert contents.skipped == 3


def test_windows_line_endings_and_byte_order_mark_are_normalised():
    [file] = read_archive(make_archive({"a.py": b"\xef\xbb\xbfx = 1\r\ny = 2\r\n"})).files
    assert file.content == "x = 1\ny = 2\n"


def test_zip_bomb_is_stopped():
    # 300 MB of zeros squeezes into about 300 KB.
    info = tarfile.TarInfo(f"demo-{SHA}/zeros.bin")
    info.size = 300 * limits.MB
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb", compresslevel=1) as out:
        out.write(info.tobuf())
        for _ in range(300):
            out.write(bytes(limits.MB))
    assert len(packed.getvalue()) < 2 * limits.MB
    with pytest.raises(IngestError, match="unpacked"):
        read_archive(packed.getvalue())


@pytest.mark.parametrize(
    ("limit", "value"),
    [("MAX_FILES", 2), ("MAX_TOTAL_SOURCE_BYTES", 10), ("MAX_ARCHIVE_ENTRIES", 2)],
)
def test_count_and_size_limits(monkeypatch, limit, value):
    monkeypatch.setattr(limits, limit, value)
    with pytest.raises(IngestError, match="too m"):
        read_archive(make_archive({f"{i}.py": "x = 1" for i in range(3)}))


@pytest.mark.parametrize("data", [b"", b"not an archive", make_archive({"a.py": "x = 1"})[:60]])
def test_broken_archives_give_a_clear_error(data):
    with pytest.raises(IngestError):
        read_archive(data)


def test_repository_without_python():
    with pytest.raises(IngestError, match=r"No Python or C\+\+ files"):
        read_archive(make_archive({"main.go": "package main"}))
