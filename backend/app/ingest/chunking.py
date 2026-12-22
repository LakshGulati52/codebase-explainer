"""Splits source files into chunks that follow the code's own structure.

Rules:
- Each function or method is one chunk, with its decorators and the comment above it.
- A class's remaining lines (its header, docstring and attributes) are 'class' chunks.
- Everything else at the top of the file is 'module' chunks.
- Chunks that are too long are split, at a blank line where possible.

So every line that isn't blank lands in exactly one chunk, and chunk text is always
the file's own lines. Citations depend on both.

tree-sitter only parses. It never imports or runs the code. When a file has syntax
errors it still returns the parts it understood, where Python's own 'ast' gives up.

Python is handled here. cpp.py does the same for C++.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import tree_sitter_python
from tree_sitter import Language, Node, Parser

from app.ingest import limits


@dataclass(frozen=True)
class CodeChunk:
    kind: str  # 'function', 'method', 'class' or 'module'
    symbol: str | None  # for example 'Account.withdraw'
    start_line: int  # counted from 1, both ends included
    end_line: int
    content: str


@dataclass(frozen=True)
class Owner:
    """What a line belongs to. 'key' tells apart two definitions with the same name."""

    key: int
    kind: str
    symbol: str | None


def chunk_source(language: str, source: str) -> list[CodeChunk]:
    # Imported here because cpp.py uses the classes above.
    from app.ingest import cpp

    lines = source.split("\n")
    if language == "cpp":
        chunks = _group(lines, cpp.assign_owners(source, lines))
        return [chunk for chunk in chunks if not cpp.is_only_punctuation(chunk.content)]
    return _group(lines, _python_owners(source, lines))


def _group(lines: list[str], owners: list[Owner]) -> list[CodeChunk]:
    """Neighbouring lines with the same owner become one chunk, or more if too long."""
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


def _python_owners(source: str, lines: list[str]) -> list[Owner]:
    """Label every line with the innermost class or outermost function around it."""
    owners = [Owner(0, "module", None)] * len(lines)

    # An explicit stack, not recursion: thousands of nested blocks in a hostile
    # file would otherwise hit Python's recursion limit.
    root = Parser(PYTHON).parse(source.encode()).root_node
    stack: list[tuple[Node, str]] = [(root, "")]
    key = 0
    while stack:
        node, prefix = stack.pop()
        children = node.named_children
        for position, child in enumerate(children):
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
                owner = Owner(key, "class", symbol)
                body = definition.child_by_field_name("body")
                if body:
                    stack.append((body, symbol + "."))
            else:
                # Functions inside this one stay part of it, so we don't look deeper.
                owner = Owner(key, "method" if prefix else "function", symbol)
            give_lines(owners, owner, children, position, lines, ("#",))
    return owners


def give_lines(
    owners: list[Owner],
    owner: Owner,
    siblings: Sequence[Node],
    position: int,
    lines: list[str],
    comment_marks: tuple[str, ...],
    last: Node | None = None,
) -> None:
    """Label the lines of siblings[position], and of the comment directly above it."""
    node = siblings[position]
    first = node.start_point[0]
    for above in reversed(siblings[:position][-limits.MAX_CHUNK_LINES :]):
        if (
            above.type != "comment"
            or above.end_point[0] != first - 1
            # not a comment after other code
            or not lines[above.start_point[0]].lstrip().startswith(comment_marks)
        ):
            break
        first = above.start_point[0]

    row, column = (last or node).end_point
    for index in range(first, min(row + 1 if column else row, len(lines))):
        owners[index] = owner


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
