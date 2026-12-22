"""Measures how often search finds the right code.

    python -m eval.run flask --index    index the exact commit the questions are about
    python -m eval.run flask            score every search mode, write eval/flask-results.md

'cxxopts' works the same way, for C++. The questions, right answers and commit are fixed
in flask.json and cxxopts.json, so scores from before and after a change can be compared.
"""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import embeddings
from app.db import get_engine
from app.ingest import service
from app.ingest.github import Snapshot
from app.models import Chunk, File, Repository
from app.search import search
from eval.metrics import TOP, Place, first_correct_rank, summarise

FOLDER = Path(__file__).parent
CACHE = FOLDER / ".cache"
SETS = ("flask", "cxxopts")
MODES = ("keyword", "vector", "hybrid")
KINDS = {
    "name": "Uses a name from the code",
    "described": "Describes it in similar words",
    "paraphrased": "Uses different words",
}


class CachedEmbedder:
    """Remembers question vectors on disk, so repeat runs cost no free allowance."""

    def __init__(self, real: embeddings.Embedder):
        self.model = real.model
        self._real = real

    def embed_query(self, query: str) -> list[float]:
        key = hashlib.sha256(f"{self.model}\n{query}".encode()).hexdigest()
        file = CACHE / f"{key}.json"
        if not file.exists():
            CACHE.mkdir(exist_ok=True)
            file.write_text(json.dumps(self._patiently(query)))
        return json.loads(file.read_text())

    def _patiently(self, query: str) -> list[float]:
        """The app gives up quickly because someone is waiting. Here we can wait."""
        for _ in range(4):
            try:
                return self._real.embed_query(query)
            except embeddings.DailyLimitReached:
                raise
            except embeddings.EmbeddingError:
                time.sleep(20)
        return self._real.embed_query(query)

    def close(self) -> None:
        pass


def load_questions(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def places(items: list[dict]) -> list[Place]:
    return [(item["path"], item["symbol"]) for item in items]


def find_repository(db: Session, wanted: dict) -> Repository:
    repo = db.scalar(select(Repository).filter_by(**wanted))
    if repo is None or repo.status != "ready":
        sys.exit("The test repository is not indexed. Run this again with --index")
    return repo


def check_answers_exist(db: Session, repo: Repository, questions: list[dict]) -> None:
    """A typo in an expected answer would look like a search failure, so stop instead."""
    rows = db.execute(
        select(File.path, Chunk.symbol)
        .join(File, File.id == Chunk.file_id)
        .where(Chunk.repository_id == repo.id)
    )
    known = {(path, symbol) for path, symbol in rows}
    missing = {place for q in questions for place in places(q["expected"])} - known
    if missing:
        sys.exit(f"Expected answers that are not in the index: {sorted(missing)}")


def evaluate(db: Session, repo: Repository, questions: list[dict]) -> dict[str, list[int | None]]:
    """For each mode, the rank of the first right answer to each question."""
    ranks: dict[str, list[int | None]] = {mode: [] for mode in MODES}
    for question in questions:
        for mode in MODES:
            used, results = search(db, repo, question["question"], mode, TOP)
            if used != mode:
                # Hybrid falls back to keywords in the app. Here that would fake the score.
                sys.exit("Embeddings are unavailable, so the scores would be wrong.")
            found = [(result.path, result.chunk.symbol) for result in results]
            ranks[mode].append(first_correct_rank(found, places(question["expected"])))
    return ranks


def report(data: dict, ranks: dict[str, list[int | None]], model: str) -> str:
    questions = data["questions"]
    repo = data["repository"]
    lines = [
        "# Search evaluation",
        "",
        f"{len(questions)} questions about `{repo['owner']}/{repo['name']}` at commit "
        f"`{repo['commit_sha'][:7]}`, embedded with `{model}`. "
        "Written by `python -m eval.run`.",
        "",
        "| Search | Right answer first (Hit@1) | In the top 5 (Hit@5) | MRR |",
        "|---|---|---|---|",
    ]
    for mode in MODES:
        score = summarise(ranks[mode])
        lines.append(f"| {mode} | {score.hit_at_1:.0%} | {score.hit_at_5:.0%} | {score.mrr:.2f} |")

    lines += ["", "## Hit@5 by kind of question", ""]
    lines += [f"| Kind | Questions | {' | '.join(MODES)} |", "|---|---|---|---|---|"]
    for kind, label in KINDS.items():
        chosen = [index for index, q in enumerate(questions) if q["kind"] == kind]
        if not chosen:
            continue
        cells = [f"{summarise([ranks[m][i] for i in chosen]).hit_at_5:.0%}" for m in MODES]
        lines.append(f"| {label} | {len(chosen)} | {' | '.join(cells)} |")

    lines += ["", "## Every question", "", "Position of the first right answer. `-` means not"]
    lines += [f"in the top {TOP}.", "", f"| Question | {' | '.join(MODES)} |", "|---|---|---|---|"]
    for index, question in enumerate(questions):
        cells = [str(ranks[mode][index] or "-") for mode in MODES]
        lines.append(f"| {question['question']} | {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"


def index(wanted: dict) -> None:
    with Session(get_engine()) as db:
        repo, must_start = service.queue_repository(db, Snapshot(**wanted))
        repo_id = repo.id
    if must_start:
        print("Indexing. The free limit is about 100 chunks a minute, so this can take a while.")
        service.index_repository(repo_id)
    with Session(get_engine()) as db:
        repo = db.get_one(Repository, repo_id)
        print(repo.status, repo.error or "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure search quality")
    parser.add_argument("set", choices=SETS)
    parser.add_argument("--index", action="store_true", help="index the test repository first")
    arguments = parser.parse_args()

    data = load_questions(arguments.set)
    if arguments.index:
        index(data["repository"])
        return

    cached = CachedEmbedder(embeddings.open_embedder())
    embeddings.open_embedder = lambda: cached
    with Session(get_engine()) as db:
        repo = find_repository(db, data["repository"])
        check_answers_exist(db, repo, data["questions"])
        text = report(data, evaluate(db, repo, data["questions"]), cached.model)
    (FOLDER / f"{arguments.set}-results.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
