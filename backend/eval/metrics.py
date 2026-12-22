"""How search quality is scored. Kept separate from the database so it is easy to test."""

from collections.abc import Sequence
from dataclasses import dataclass

TOP = 10

Place = tuple[str, str | None]  # (path, symbol)


@dataclass(frozen=True)
class Score:
    hit_at_1: float
    hit_at_5: float
    mrr: float


def first_correct_rank(found: Sequence[Place], expected: Sequence[Place]) -> int | None:
    """Position, from 1, of the first right answer in the top 10. None if there is none."""
    for rank, place in enumerate(found[:TOP], start=1):
        if place in expected:
            return rank
    return None


def summarise(ranks: Sequence[int | None]) -> Score:
    """
    Hit@k  share of questions with a right answer in the first k results
    MRR    average of 1/rank: 1.0 if always first, 0.5 if always second, 0 for a miss
    """
    total = len(ranks)
    return Score(
        hit_at_1=sum(rank == 1 for rank in ranks) / total,
        hit_at_5=sum(rank is not None and rank <= 5 for rank in ranks) / total,
        mrr=sum(1 / rank for rank in ranks if rank) / total,
    )
