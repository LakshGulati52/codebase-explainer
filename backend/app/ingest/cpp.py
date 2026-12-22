"""Finds the functions and classes in C++ files. The rules are in chunking.py.

C++ is harder than Python for one reason: macros. In 'class FMT_API writer {', the
parser can't know that FMT_API is a macro, and takes the whole class for a function.
So macros in such places are replaced by spaces, in a copy used only for parsing.
Every position stays the same, and the stored code is never changed.
"""

import re

import tree_sitter_cpp
from tree_sitter import Language, Node, Parser

from app.ingest.chunking import Owner, give_lines

CPP = Language(tree_sitter_cpp.language())

# Blocks that can hold definitions without being definitions.
CONTAINERS = frozenset(
    {
        "ERROR",
        "declaration_list",
        "friend_declaration",
        "linkage_specification",  # extern "C" { ... }
        "preproc_elif",
        "preproc_elifdef",
        "preproc_else",
        "preproc_if",
        "preproc_ifdef",
    }
)
TYPES = frozenset({"class_specifier", "enum_specifier", "struct_specifier", "union_specifier"})
# Wrappers around a type definition, as in 'typedef struct { ... } Point;'
DECLARATIONS = frozenset({"declaration", "field_declaration", "type_definition"})

MAX_SYMBOL_LENGTH = 120
# Classes are often full of one-line methods, such as 'int size() const { return size_; }'.
# Up to this length they stay in the class's chunk. Alone, they would mean very little.
SHORT_METHOD_LINES = 5

MACRO_NAME = re.compile(r"[A-Z][A-Z0-9_]{2,}")
MACRO = r"[A-Z][A-Z0-9_]{2,}(?:\([^()\n]*\))?"
HIDDEN_MACROS = (
    # A macro alone on its line, unless a body follows, as in 'TEST(Queue, Push)\n{'.
    re.compile(rf"^[ \t]*{MACRO}[ \t]*$(?!\n[ \t]*\{{)", re.MULTILINE),
    # class FMT_API writer
    re.compile(rf"(?<=\bclass)[ \t]+{MACRO}(?=[ \t]+[A-Za-z_])"),
    re.compile(rf"(?<=\bstruct)[ \t]+{MACRO}(?=[ \t]+[A-Za-z_])"),
    # FMT_API void print(...)
    re.compile(rf"^[ \t]*(?:{MACRO}[ \t]+)+(?=[A-Za-z_][\w:]*[ \t*&<(])", re.MULTILINE),
    # static FMT_CONSTEXPR void print(...), and the same after 'template <...>'
    re.compile(
        rf"(?:\b(?:static|inline|explicit|friend|virtual|constexpr)|(?<=>))[ \t]+{MACRO}"
        r"(?=[ \t]+[A-Za-z_])"
    ),
    # void close() LOCKS_EXCLUDED(mutex) {
    re.compile(rf"(?:(?<=\))|\bconst|\boverride)\n?[ \t]+{MACRO}(?=\s*[{{;:])"),
)
# The condition of an #if is not C++, and often confuses the parser. It may continue on
# the next line after a backslash.
CONDITION = re.compile(r"^([ \t]*#[ \t]*(?:el)?if[ \t]+)((?:[^\n]*\\\n)*[^\n]*)", re.MULTILINE)

# Lines that say nothing on their own: '}  // namespace fmt', 'public:', '#endif'.
PUNCTUATION = re.compile(
    r"[\s{}();]*(?://.*)?"
    r"|\s*(?:inline\s+)?namespace[\s\w:]*\{?\s*(?://.*)?"
    r"|\s*(?:public|private|protected)\s*:\s*(?://.*)?"
    r"|\s*#\s*(?:else|endif)\b.*"
)


def is_only_punctuation(content: str) -> bool:
    lines = content.split("\n")
    if all(line.lstrip().startswith("//") for line in lines):
        return False  # a real comment
    return all(PUNCTUATION.fullmatch(line) for line in lines)


def assign_owners(source: str, lines: list[str]) -> list[Owner]:
    """Label every line with the innermost class or outermost function around it."""
    owners = [Owner(0, "module", None)] * len(lines)
    key = 0

    root = Parser(CPP).parse(_hide_macros(source).encode()).root_node
    # Each entry: a block, the names around it, and whether it is inside a class.
    stack: list[tuple[Node, str, bool]] = [(root, "", False)]
    while stack:
        node, prefix, in_class = stack.pop()
        children = node.named_children
        for position, child in enumerate(children):
            definition = _unwrap_template(child)
            last = None

            if definition.type == "namespace_definition":
                name = definition.child_by_field_name("name")
                body = definition.child_by_field_name("body")
                if body:
                    inner = f"{prefix}{_text(name)}::" if name else prefix
                    stack.append((body, inner, False))
                continue

            if definition.type == "function_definition":
                length = child.end_point[0] - child.start_point[0] + 1
                if in_class and length <= SHORT_METHOD_LINES:
                    continue
                name, qualified = _function_name(definition, in_class)
                kind = "method" if in_class or qualified else "function"
            elif body := _test_body(children, position):
                name, kind, last = _text(definition).strip(), "function", body
            elif found := _type_with_body(definition):
                name, body = found
                kind = "class"
                stack.append((body, f"{prefix}{name}::", True))
            else:
                if child.type in CONTAINERS:
                    stack.append((child, prefix, in_class))
                continue

            key += 1
            owner = Owner(key, kind, (prefix + name)[:MAX_SYMBOL_LENGTH])
            give_lines(owners, owner, children, position, lines, ("//", "/*"), last)
    return owners


def _hide_macros(source: str) -> str:
    """The result has the same lines and columns as the source, but may not be valid C++."""
    for pattern in HIDDEN_MACROS:
        source = pattern.sub(lambda match: _blank(match[0]), source)
    return CONDITION.sub(_hide_condition, source)


def _hide_condition(match: re.Match) -> str:
    """'#if FMT_HAS(x::y)' -> '#if 0          '"""
    blank = _blank(match[2])
    return match[1] + (blank and "0" + blank[1:])


def _blank(text: str) -> str:
    """Spaces of the same length in bytes, because the parser counts bytes."""
    return "\n".join(" " * len(line.encode()) for line in text.split("\n"))


def _text(node: Node) -> str:
    return " ".join(node.text.decode().split())


def _unwrap_template(node: Node) -> Node:
    while node.type == "template_declaration" and node.named_children:
        node = node.named_children[-1]
    return node


def _type_with_body(node: Node) -> tuple[str, Node] | None:
    """The name and body of a class, struct, union or enum defined here."""
    declared = None
    if node.type in DECLARATIONS:
        declared = node.child_by_field_name("declarator")
        node = node.child_by_field_name("type") or node
    if node.type not in TYPES:
        return None
    body = node.child_by_field_name("body")
    while declared and (inner := declared.child_by_field_name("declarator")):
        declared = inner  # 'struct { ... } limits = { ... };'
    name = node.child_by_field_name("name") or declared
    # One without a name, such as a union inside a class, stays part of what is around it.
    return (_plain_name(name), body) if body and name else None


def _function_name(definition: Node, in_class: bool) -> tuple[str, bool]:
    """The name, and whether it is written like 'Account::withdraw'."""
    whole = node = definition.child_by_field_name("declarator")
    while node and node.type != "operator_cast":
        if node.type in ("reference_declarator", "parenthesized_declarator") and (
            node.named_children
        ):
            node = node.named_children[-1]  # these have no 'declarator' field
        elif inner := node.child_by_field_name("declarator"):
            node = inner
        else:
            break
    if node is None:
        return "?", False
    name = _plain_name(node)
    has_type = definition.child_by_field_name("type") is not None
    if MACRO_NAME.fullmatch(name) and not in_class and not has_type:
        # A macro such as TEST(Queue, Push). Its arguments are what names the test.
        return _text(whole), False
    return name, "::" in name


def _plain_name(node: Node) -> str:
    """'Stack<T>::push' -> 'Stack::push', and 'operator bool() const' -> 'operator bool'."""
    parts = []
    while node.type == "qualified_identifier":
        scope = node.child_by_field_name("scope")
        if scope:
            parts.append(_without_arguments(scope))
        node = node.child_by_field_name("name")
    parts.append(_without_arguments(node))
    return "::".join(parts)


def _without_arguments(node: Node) -> str:
    if node.type == "operator_cast":
        return "operator " + _text(node.child_by_field_name("type") or node)
    if node.type in ("template_type", "template_function", "template_method"):
        node = node.child_by_field_name("name") or node
    return _text(node)


def _test_body(siblings: list[Node], position: int) -> Node | None:
    """The body of 'TEST_CASE("adds numbers") { ... }', which parses as two statements."""
    node = siblings[position]
    if (
        node.type == "expression_statement"
        and node.named_children
        and node.named_children[0].type == "call_expression"
        and not node.text.endswith(b";")
        and position + 1 < len(siblings)
        and siblings[position + 1].type == "compound_statement"
    ):
        return siblings[position + 1]
    return None
