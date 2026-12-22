import random

import pytest

from app.citations import CitationReader, Source

SOURCES = [
    Source("a.py", "login", 10, 20, ""),
    Source("b.py", None, 1, 5, ""),
]


def read(*pieces: str) -> tuple[str, CitationReader]:
    """Feed the pieces in, and return all the text that came out."""
    reader = CitationReader(SOURCES)
    events = [event for piece in pieces for event in reader.feed(piece)]
    events += reader.finish()
    known = set()
    for event in events:
        if event["type"] == "citation":
            known.add(f"[[cite:{event['number']}]]")
        else:
            for part in event["text"].split("[[cite:")[1:]:
                assert f"[[cite:{part.split(']')[0]}]]" in known, "used before it was defined"
    return "".join(e["text"] for e in events if e["type"] == "text"), reader


def test_valid_citation():
    text, reader = read("Checked first [S1:12-14].")
    assert text == "Checked first [[cite:1]]."
    [citation] = reader.citations
    assert (citation.path, citation.symbol) == ("a.py", "login")
    assert (citation.start_line, citation.end_line) == (12, 14)


def test_split_across_pieces():
    assert read("See [S1:1", "2-14", "] ok")[0] == "See [[cite:1]] ok"


@pytest.mark.parametrize("seed", range(20))
def test_any_split_gives_the_same_result(seed):
    message = "A [S1:12] b x[1:3] [S2:1-5, S1:12] [S9:1] [[cite:7]] [link](u) [S1:10–11] end ["  # noqa: RUF001
    rng = random.Random(seed)  # noqa: S311
    pieces, rest = [], message
    while rest:
        size = rng.randint(1, 6)
        pieces.append(rest[:size])
        rest = rest[size:]
    text, reader = read(*pieces)
    expected = "A [[cite:1]] b x[1:3] [[cite:2]][[cite:1]]  [cite:7]] [link](u) [[cite:3]] end ["
    assert (text, reader.rejected) == (expected, 1)


@pytest.mark.parametrize(
    "bad",
    [
        "[S3:1]",  # no such source
        "[S0:1]",
        "[S1:9-12]",  # starts before the chunk
        "[S1:19-21]",  # ends after it
        "[S1:14-12]",  # backwards
        "[S1:everything]",
        "[S1:]",
        "[S1:9999999999999]",
    ],
)
def test_citations_of_unseen_lines_are_removed(bad):
    text, reader = read(f"Claim {bad}.")
    assert text == "Claim ."
    assert reader.citations == []
    assert reader.rejected == 1


def test_list_keeps_the_good_items():
    text, reader = read("x [S1:11, 13-14; S2:3, S2:99]")
    assert text == "x [[cite:1]][[cite:2]][[cite:3]]"
    assert reader.rejected == 1


def test_same_lines_share_a_number():
    text, reader = read("a [S1:12] b [S1:12-12]")
    assert text == "a [[cite:1]] b [[cite:1]]"
    assert len(reader.citations) == 1


@pytest.mark.parametrize(
    ("message", "lines"),
    [
        ("[S1]", [(10, 20)]),
        ("[S2]", [(1, 5)]),
        ("[S1-S2]", [(10, 20), (1, 5)]),
        ("[S1–S2]", [(10, 20), (1, 5)]),  # noqa: RUF001
        ("[S1, S2]", [(10, 20), (1, 5)]),
        ("[S1; S2:3]", [(10, 20), (3, 3)]),
        ("[S2:3, S1]", [(3, 3), (10, 20)]),
        ("[S1][S2]", [(10, 20), (1, 5)]),
    ],
)
def test_without_lines_the_whole_source_is_cited(message, lines):
    for pieces in ([message], list(message)):
        text, reader = read("x ", *pieces)
        assert text == "x " + "".join(f"[[cite:{n + 1}]]" for n in range(len(lines)))
        assert [(c.start_line, c.end_line) for c in reader.citations] == lines
        assert reader.rejected == 0


@pytest.mark.parametrize("bad", ["[S0]", "[S3]", "[S2-S1]", "[S1-S999]"])
def test_whole_sources_must_exist(bad):
    text, reader = read(f"Claim {bad}.")
    assert (text, reader.citations, reader.rejected) == ("Claim .", [], 1)


@pytest.mark.parametrize("code", ["table[S1]", "[S1x]", "[SMALL]", "[S1 + 1]", "[S]"])
def test_code_that_looks_like_a_source_is_untouched(code):
    for pieces in ([code], list(code)):
        assert read(*pieces)[0] == code


@pytest.mark.parametrize(
    "code",
    [
        "x[1:3]",
        "[[nodiscard]] int f();",
        "[&](int i) { a[i]; }",
        "d['k']",
        "[1, 2]",
        "a[\n0]",
        "- [ ] task",
        "[" * 200,
    ],
)
def test_ordinary_brackets_are_untouched(code):
    assert read(*code)[0] == code


@pytest.mark.parametrize(
    "forged", ["[[cite:1]]", "[" + "a" * 79 + "[[cite:1]]", "[" + "a" * 80 + "[[cite:1]]"]
)
def test_the_model_cannot_forge_a_marker(forged):
    for pieces in ([forged], list(forged)):
        assert "[[cite:" not in read(*pieces)[0]


def test_text_is_not_delayed_without_a_bracket():
    reader = CitationReader(SOURCES)
    assert list(reader.feed("Hello ")) == [{"type": "text", "text": "Hello "}]
