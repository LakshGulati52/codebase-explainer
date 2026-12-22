import time

import pytest

from app.ingest import limits
from app.ingest.archive import read_archive
from app.ingest.chunking import chunk_source
from app.ingest.cpp import _hide_macros, is_only_punctuation
from tests.helpers import make_archive

SAMPLE = """\
#include <string>

namespace bank {

// One account.
// Not thread-safe.
class Account {
 public:
  int balance() const { return balance_; }

  /* Takes money out. */
  bool withdraw(int amount) {
    if (amount > balance_) {
      return false;
    }
    balance_ -= amount;
    return true;
  }

 private:
  int balance_ = 0;
};

enum class Currency { INR, USD };

template <typename T>
T Vault<T>::open(const std::string& key) {
  return T(key);
}

}  // namespace bank

int main() { return 0; }
"""


def chunks(source: str):
    return chunk_source("cpp", source)


def symbols(source: str) -> list[tuple]:
    return [(c.kind, c.symbol) for c in chunks(source) if c.kind != "module"]


def assert_covers_every_line_once(source: str) -> None:
    lines = source.split("\n")
    seen = [0] * len(lines)
    for chunk in chunks(source):
        assert chunk.content == "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
        assert chunk.end_line - chunk.start_line < limits.MAX_CHUNK_LINES
        for number in range(chunk.start_line - 1, chunk.end_line):
            seen[number] += 1
    for line, count in zip(lines, seen, strict=True):
        assert count == 1 or (count == 0 and is_only_punctuation(line)), line


def test_follows_functions_and_classes():
    found = [(c.kind, c.symbol, c.start_line, c.end_line) for c in chunks(SAMPLE)]
    assert found == [
        ("module", None, 1, 3),
        ("class", "bank::Account", 5, 9),  # with its comment and its one-line method
        ("method", "bank::Account::withdraw", 11, 18),
        ("class", "bank::Account", 20, 22),
        ("class", "bank::Currency", 24, 24),
        ("method", "bank::Vault::open", 26, 29),
        ("function", "main", 33, 33),
    ]
    assert_covers_every_line_once(SAMPLE)


BODY = "{\n  a();\n  b();\n  c();\n  d();\n}\n"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("int* f() " + BODY, ("function", "f")),
        ("int& f() " + BODY, ("function", "f")),
        ("auto f() -> int " + BODY, ("function", "f")),
        ("int (*f(int a))(int) " + BODY, ("function", "f")),
        ("void A::f() const noexcept " + BODY, ("method", "A::f")),
        ("A::A(int x) : x_(x) " + BODY, ("method", "A::A")),
        ("A::~A() " + BODY, ("method", "A::~A")),
        ("DB::~DB() " + BODY, ("method", "DB::~DB")),
        ("bool operator==(A a, A b) " + BODY, ("function", "operator==")),
        ("A::operator bool() const " + BODY, ("method", "A::operator bool")),
        ("template <class T>\nvoid A<T>::f() " + BODY, ("method", "A::f")),
        ("template <>\nvoid f<int>() " + BODY, ("function", "f")),
        ("namespace a::b {\nvoid f() " + BODY + "}", ("function", "a::b::f")),
        ("namespace {\nvoid f() " + BODY + "}", ("function", "f")),
        ('extern "C" {\nvoid f() ' + BODY + "}", ("function", "f")),
        ("#if A(x::y)\nvoid f() " + BODY + "#endif", ("function", "f")),
        ("#if A && \\\n  B(<c>)\nvoid f() " + BODY + "#endif", ("function", "f")),
        ("typedef struct {\n  int x;\n} Point;", ("class", "Point")),
        ("struct {\n  int x;\n} limits = {1};", ("class", "limits")),
        ("union U {\n  int x;\n};", ("class", "U")),
        ("template <typename T>\nstruct S<T*> {\n  int x;\n};", ("class", "S")),
        ("TEST(Queue, Push) " + BODY, ("function", "TEST(Queue, Push)")),
        ("TEST_F(Queue, Push)\n" + BODY, ("function", "TEST_F(Queue, Push)")),
        ('TEST_CASE("adds numbers")\n' + BODY, ("function", 'TEST_CASE("adds numbers")')),
        # Macros the parser can't know about
        ("class MY_API A : public B {\n  int x;\n};", ("class", "A")),
        ("struct MY_ALIGN(8) A {\n  int x;\n};", ("class", "A")),
        ("MY_BEGIN_NAMESPACE\nnamespace a {\nvoid f() " + BODY + "}", ("function", "a::f")),
        ("MY_API void f() " + BODY, ("function", "f")),
        ("static MY_INLINE void f() " + BODY, ("function", "f")),
        ("template <class T> MY_INLINE void f() " + BODY, ("function", "f")),
        ("void A::f() MY_LOCKS(mu_) " + BODY, ("method", "A::f")),
        ("void A::f()\n    MY_LOCKS(mu_) " + BODY, ("method", "A::f")),
    ],
)
def test_names(source, expected):
    assert symbols(source) == [expected]
    assert_covers_every_line_once(source)


def test_long_methods_get_their_own_chunk_and_short_ones_stay():
    source = "class A {\n  int x() { return 1; }\n  void f() " + BODY + "};"
    assert symbols(source) == [("class", "A"), ("method", "A::f")]


def test_comment_after_code_is_not_moved():
    source = "int x = 1;  // about x\nvoid f() " + BODY
    assert chunks(source)[1].start_line == 2


def test_hiding_macros_keeps_every_position():
    source = "class MY_API A {};\n#if Ä(x) && \\\n   ü\nMY_BEGIN\nvoid f() MY_LOCKS(é) {}\n"
    hidden = _hide_macros(source)
    assert "MY_" not in hidden
    sizes = [[len(line.encode()) for line in text.split("\n")] for text in (source, hidden)]
    assert sizes[0] == sizes[1]


def test_punctuation_is_dropped_but_comments_are_kept():
    assert chunks("}\n#endif\n") == []
    assert [c.content for c in chunks("// Licence\n// More\n")] == ["// Licence\n// More"]


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n\n",
        "// é\nint 名前() { return 1; }\n",
        'auto s = R"x(\nclass Fake {\n)x";\nvoid f() {}\n',
        'R"x(' * 30_000,
        "{" * 100_000,
        "(" * 100_000,
        "a<" * 60_000,
        "class A {" * 20_000,
        "namespace a {" * 15_000,
        "template <" * 18_000,
        "#if A\n" * 30_000,
        "#if A \\\n" * 24_000,
        "class AAA(" * 20_000,
        "AAA(" * 50_000,
        "AAA " * 50_000,
        "A" * limits.MAX_FILE_BYTES,
        " " * limits.MAX_FILE_BYTES,
        ") " * 100_000,
        "void f() {}\n" * 16_000,
        "// x\n" * 40_000,
        "*" * 100_000 + "f() {}",
        "a::" * 60_000 + "f() {}",
        "int " + "(" * 50_000 + "f" + ")" * 50_000 + "() {}",
    ],
    ids=lambda s: repr(s[:12]),
)
def test_strange_and_hostile_files(source):
    start = time.monotonic()
    assert_covers_every_line_once(source)
    assert time.monotonic() - start < 10


def test_archive_labels_languages():
    data = make_archive({"a.py": "x = 1", "b.cc": "int x;", "b.h": "int x;", "c.rs": "x"})
    found = [(file.path, file.language) for file in read_archive(data).files]
    assert found == [("a.py", "python"), ("b.cc", "cpp"), ("b.h", "cpp")]
