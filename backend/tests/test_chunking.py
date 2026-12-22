from pathlib import Path

import alembic
import fastapi
import pytest

from app.ingest import limits
from app.ingest.chunking import build_search_text, chunk_source

SAMPLE = '''\
"""Bank."""
import os

LIMIT = 5


# Opens the bank.
@cached
def open_bank():
    def helper():
        return 1
    return helper


class Account:
    """One account."""

    currency = "INR"

    def __init__(self):
        self.balance = 0

    @property
    async def total(self):
        return self.balance

    class Meta:
        ordering = 1

    active = True


print(LIMIT)
'''


def chunk_python(source: str):
    return chunk_source("python", source)


def summary(source: str) -> list[tuple]:
    return [(c.kind, c.symbol, c.start_line, c.end_line) for c in chunk_python(source)]


def assert_covers_every_line_once(source: str) -> None:
    lines = source.split("\n")
    seen = [0] * len(lines)
    for chunk in chunk_python(source):
        assert chunk.content == "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
        for number in range(chunk.start_line - 1, chunk.end_line):
            seen[number] += 1
    for line, count in zip(lines, seen, strict=True):
        assert count == 1 or (count == 0 and not line.strip())


def test_follows_functions_and_classes():
    assert summary(SAMPLE) == [
        ("module", None, 1, 4),
        ("function", "open_bank", 7, 12),  # comment, decorator and nested function included
        ("class", "Account", 15, 18),
        ("method", "Account.__init__", 20, 21),
        ("method", "Account.total", 23, 25),
        ("class", "Account.Meta", 27, 28),
        ("class", "Account", 30, 30),
        ("module", None, 33, 33),
    ]
    assert_covers_every_line_once(SAMPLE)


def test_definitions_inside_if_and_try_are_found():
    source = (
        "try:\n    import a\nexcept ImportError:\n    def a():\n        pass\nelse:\n    x = 1\n"
    )
    assert ("function", "a", 4, 5) in summary(source)
    assert_covers_every_line_once(source)


def test_same_name_twice_stays_two_chunks():
    source = "def f():\n    return 1\ndef f():\n    return 2\n"
    assert summary(source) == [("function", "f", 1, 2), ("function", "f", 3, 4)]


def test_comment_after_code_is_not_moved():
    source = "x = 1  # about x\ndef f():\n    pass\n"
    assert summary(source) == [("module", None, 1, 1), ("function", "f", 2, 3)]


def test_long_function_is_split_at_a_blank_line():
    body = [f"    x{i} = {i}" for i in range(200)]
    body[99] = ""
    source = "def big():\n" + "\n".join(body)
    chunks = chunk_python(source)
    assert [(c.symbol, c.start_line, c.end_line) for c in chunks] == [
        ("big", 1, 100),
        ("big", 102, 201),
    ]
    assert_covers_every_line_once(source)


@pytest.mark.parametrize(
    ("bad_line", "found"),
    [
        ("def broken(:\n    x = 1", {"good"}),
        ("def broken():\n    x = = 2", {"good", "broken", "later"}),
        ("def broken():\n    print 'Python 2'", {"good", "broken", "later"}),
    ],
)
def test_syntax_errors_do_not_lose_the_whole_file(bad_line, found):
    source = f"def good():\n    return 1\n\n{bad_line}\n\ndef later():\n    return 3\n"
    assert found <= {c.symbol for c in chunk_python(source)}
    assert_covers_every_line_once(source)


def nested(keyword: str) -> str:
    depth = 550
    return (
        "\n".join(" " * i + f"{keyword.format(i)}:" for i in range(depth))
        + "\n"
        + " " * depth
        + "x"
    )


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n\n\n",
        "x = 1",
        "é = 'ü'\ndef 名前():\n    return '🙂'\n",
        "x = '\f'\n\fdef f():\n    pass\n",
        "a\rb\ndef f(): pass\n",
        nested("if x{}"),
        nested("class C{}"),
        "(" * 50_000,
        "def f(" * 20_000,
        "x" * limits.MAX_FILE_BYTES,
        "}{)(" * 40_000,
        "def f():\n" * 20_000,
    ],
    ids=lambda s: repr(s[:12]),
)
def test_strange_and_hostile_files(source):
    assert_covers_every_line_once(source)


@pytest.mark.parametrize("package", [fastapi, alembic], ids=lambda p: p.__name__)
def test_real_code(package):
    """Real library code: every line covered once, every chunk within limits."""
    files = sorted(Path(package.__file__).parent.rglob("*.py"))
    assert len(files) > 30
    for file in files:
        source = file.read_text(encoding="utf-8")
        assert_covers_every_line_once(source)
        for chunk in chunk_python(source):
            assert chunk.end_line - chunk.start_line < limits.MAX_CHUNK_LINES
            assert len(chunk.content) <= limits.MAX_CHUNK_CHARS


def test_search_text_splits_names():
    text = build_search_text("src/user_api.py", "getUserById", "parseHTTPResponse2(x)")
    words = text.lower().split()
    assert {"user", "api", "getuserbyid", "get", "by", "id", "http", "response", "2"} <= set(words)
