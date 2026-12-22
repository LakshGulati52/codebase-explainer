"""Finds citations in the model's text as it streams, and checks every one.

The model is told to write [S2:14-18], meaning source 2, lines 14 to 18. It can
get that wrong, or be tricked by text inside the repository. So a citation is
shown only if it points at lines the model was really given.

Sometimes it leaves out the lines: [S2], or [S2-S4]. That cites the whole source.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass

# 'S' matters: without it, the Python slice x[1:3] would look like a citation.
WHOLE = r"S\d{1,3}(?:\s*[-–]\s*S\d{1,3})?"  # noqa: RUF001
CITATION = re.compile(
    r"\[(?P<items>S\d{1,3}:[^\[\]\n]*)\]"
    # After a letter or digit, as in 'table[S1]', this is code and not a citation.
    rf"|(?<!\w)\[(?P<whole>{WHOLE}(?:\s*[,;][^\[\]\n]*)?)\]"
)
WHOLE_ITEM = re.compile(r"S(\d{1,3})(?:\s*[-–]\s*S(\d{1,3}))?")  # noqa: RUF001
ITEM = re.compile(r"(?:S(\d{1,3}):)?\s*L?(\d{1,7})(?:\s*[-–]\s*L?(\d{1,7}))?")
MARKER = "[[cite:"
LONGEST_CITATION = 80


@dataclass(frozen=True)
class Source:
    """A chunk shown to the model."""

    path: str
    symbol: str | None
    start_line: int
    end_line: int
    content: str


@dataclass(frozen=True)
class Citation:
    number: int  # as shown to the reader: 1, 2, 3 in order of appearance
    path: str
    symbol: str | None
    start_line: int
    end_line: int


class CitationReader:
    """Feed it raw text. It returns events that are safe to show.

    {"type": "citation", "number": 1, "path": ..., "start_line": ..., ...}
    {"type": "text", "text": "Passwords are hashed [[cite:1]]."}

    A citation event always comes before the text that uses its number.
    """

    def __init__(self, sources: Sequence[Source]):
        self._sources = sources
        self._before = ""  # the last character already sent on, if it is a letter or digit
        self._waiting = ""  # text after a '[' that hasn't been closed yet
        self.citations: list[Citation] = []
        self.rejected = 0

    def feed(self, text: str) -> Iterator[dict]:
        """The model may send '[S1:1' and then '1-12]', so hold back an open bracket."""
        self._waiting += text
        ready = ""
        while self._waiting:
            start = self._waiting.find("[")
            if start == -1:
                start = len(self._waiting)
            ready += self._waiting[:start]
            self._waiting = self._waiting[start:]
            if not self._waiting:
                break
            end = re.search(r"[\]\n]", self._waiting)
            if end:
                size = end.end()
            elif len(self._waiting) > LONGEST_CITATION:
                # Too long to be a citation. Let it go, but keep any later '[' waiting.
                size = self._waiting.rfind("[") or len(self._waiting)
            else:
                break
            ready += self._waiting[:size]
            self._waiting = self._waiting[size:]
        yield from self._events(ready)

    def finish(self) -> Iterator[dict]:
        rest, self._waiting = self._waiting, ""
        yield from self._events(rest)

    def _events(self, text: str) -> Iterator[dict]:
        known = len(self.citations)
        # Only this class may write markers. Break any that came from the model.
        if text:
            sent = len(self._before)
            text = self._before + text.replace(MARKER, "[cite:")
            self._before = text[-1] if re.match(r"\w", text[-1]) else ""
            text = CITATION.sub(self._replace, text)[sent:]
        for citation in self.citations[known:]:
            yield {"type": "citation", **asdict(citation)}
        if text:
            yield {"type": "text", "text": text}

    def _replace(self, match: re.Match) -> str:
        markers = []
        source_number = None
        for item in re.split(r"[,;]", match["items"] or match["whole"]):
            whole = WHOLE_ITEM.fullmatch(item.strip())
            if whole:
                first = int(whole[1])
                source_number = int(whole[2] or first)
                numbers = self._check_whole(first, source_number)
                markers += [f"{MARKER}{number}]]" for number in numbers]
                self.rejected += not numbers
                continue
            parsed = ITEM.fullmatch(item.strip())
            if parsed:
                # In '[S1:3-4, 9]' the second item means source 1 as well.
                source_number = int(parsed[1]) if parsed[1] else source_number
                start = int(parsed[2])
                number = self._check(source_number, start, int(parsed[3] or start))
                if number:
                    markers.append(f"{MARKER}{number}]]")
                    continue
            self.rejected += 1
        return "".join(markers)

    def _check_whole(self, first: int, last: int) -> list[int]:
        if not 1 <= first <= last <= len(self._sources):
            return []
        return [
            self._check(number, source.start_line, source.end_line)
            for number, source in enumerate(self._sources[first - 1 : last], start=first)
        ]

    def _check(self, source_number: int | None, start: int, end: int) -> int | None:
        if not source_number or source_number > len(self._sources):
            return None
        source = self._sources[source_number - 1]
        if not source.start_line <= start <= end <= source.end_line:
            return None
        for citation in self.citations:
            if (citation.path, citation.start_line, citation.end_line) == (source.path, start, end):
                return citation.number
        citation = Citation(len(self.citations) + 1, source.path, source.symbol, start, end)
        self.citations.append(citation)
        return citation.number
