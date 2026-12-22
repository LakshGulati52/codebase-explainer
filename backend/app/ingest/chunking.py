"""Splits Python files into chunks that follow the code's own structure.

Rules:
- Each function or method is one chunk, with its decorators and the comment above it.
- A class's remaining lines (its header, docstring and attributes) are 'class' chunks.
- Everything else at the top of the file is 'module' chunks.
- Chunks that are too long are split, at a blank line where possible.

So every line that isn't blank lands in exactly one chunk, and chunk text is always
the file's own lines. Citations depend on both.

tree-sitter only parses. It never imports or runs the code. When a file has syntax
errors it still returns the parts it understood, where Python's own 'ast' gives up.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

import tree_sitter_python
from tree_sitter import Language, Node, Parser

from app.ingest import limits

PYTHON = Language(tree_sitter_python.language())

# Blocks that can hold definitions without being definitions, as in
# 'if sys.platform == "win32": def f(): ...'
CONTAINERS = frozenset(
    {
        "ERROR",  # code around a syntax error: keep whatever could be parsed
        "block",
        "case_clause",
        "elif_clause",
        "else_clause",
        "except_clause",
        "finally_clause",
        "for_statement",
        "if_statement",
        "match_statement",
        "try_statement",
        "while_statement",
        "with_statement",
    }
)


@dataclass(frozen=True)
class CodeChunk:
    kind: str  # 'function', 'method', 'class' or 'module'
    symbol: str | None  # for example 'Account.withdraw'
    start_line: int  # counted from 1, both ends included
    end_line: int
    content: str


@dataclass(frozen=True)
class _Owner:
    """What a line belongs to. 'key' tells apart two definitions with the same name."""

    key: int
    kind: str
    symbol: str | None


def chunk_python(source: str) -> list[CodeChunk]:
    lines = source.split("\n")
    owners = _assign_owners(source, lines)

    chunks: list[CodeChunk] = []
    start = 0
    for index in range(1, len(lines) + 1):
        if index == len(lines) or owners[index] != owners[start]:
            owner = owners[start]
            for first, last in _split(lines, start, index - 1):
                content = "\n".join(lines[first : last + 1])
                chunks.append(CodeChunk(owner.kind, owner.symbol, first + 1, last + 1, content))
            start = index
    return chunks


def _assign_owners(source: str, lines: list[str]) -> list[_Owner]:
    """Label every line with the innermost class or outermost function around it."""
    owners = [_Owner(0, "module", None)] * len(lines)

    # An explicit stack, not recursion: thousands of nested blocks in a hostile
    # file would otherwise hit Python's recursion limit.
    root = Parser(PYTHON).parse(source.encode()).root_node
    stack: list[tuple[Node, str]] = [(root, "")]
    key = 0
    while stack:
        node, prefix = stack.pop()
        for child in node.named_children:
            definition = child
            if child.type == "decorated_definition":
                definition = child.child_by_field_name("definition") or child

            if definition.type not in ("function_definition", "class_definition"):
                if child.type in CONTAINERS:
                    stack.append((child, prefix))
                continue

            key += 1
            name = definition.child_by_field_name("name")
            symbol = prefix + (name.text.decode() if name else "?")
            if definition.type == "class_definition":
                owner = _Owner(key, "class", symbol)
                body = definition.child_by_field_name("body")
                if body:
                    stack.append((body, symbol + "."))
            else:
                # Functions inside this one stay part of it, so we don't look deeper.
                owner = _Owner(key, "method" if prefix else "function", symbol)

            first = _include_comments_above(child, lines)
            for row in range(first, min(_last_row(child) + 1, len(lines))):
                owners[row] = owner
    return owners


def _last_row(node: Node) -> int:
    row, column = node.end_point
    return row if column else row - 1


def _include_comments_above(node: Node, lines: list[str]) -> int:
    """First row of the comment directly above a definition, or of the definition."""
    first = node.start_point[0]
    above = node.prev_named_sibling
    while (
        above
        and above.type == "comment"
        and above.start_point[0] == first - 1
        and lines[first - 1].lstrip().startswith("#")  # not a comment after other code
    ):
        first -= 1
        above = above.prev_named_sibling
    return first


def _split(lines: list[str], first: int, last: int) -> Iterator[tuple[int, int]]:
    """Trim blank edges, then cut the range into pieces within the size limits."""
    while first <= last:
        if not lines[first].strip():
            first += 1
            continue

        end = first
        size = len(lines[first])
        while (
            end < last
            and end + 1 - first < limits.MAX_CHUNK_LINES
            and size + 1 + len(lines[end + 1]) <= limits.MAX_CHUNK_CHARS
        ):
            end += 1
            size += 1 + len(lines[end])

        if end < last:
            # Prefer a blank line, unless that would make a very short piece.
            for row in range(end, first + (end - first) // 2, -1):
                if not lines[row].strip():
                    end = row
                    break

        next_first = end + 1
        while not lines[end].strip():
            end -= 1
        yield first, end
        first = next_first


WORD = re.compile(r"\w+")
WORD_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_a-zA-Z]+")


def build_search_text(path: str, symbol: str | None, content: str) -> str:
    """Text for keyword search: each name whole, then split into its words.

    'getUserById' -> 'getUserById get User By Id', so a search for 'user' finds it.
    """
    return split_words(f"{path} {symbol or ''} {content}")


def split_words(text: str) -> str:
    words = []
    for word in WORD.findall(text):
        words.append(word)
        parts = WORD_PART.findall(word)
        if len(parts) > 1:
            words += parts
    return " ".join(words)
