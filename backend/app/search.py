"""Finds the chunks most relevant to a question.

keyword  BM25 over exact words. Best for names: 'make_response'
vector   distance between embeddings. Best for meaning: 'where are cookies signed?'
hybrid   both, merged by rank
"""

import logging
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import bindparam, select, text
from sqlalchemy.dialects.postgresql import ARRAY, TEXT
from sqlalchemy.orm import Session

from app import embeddings
from app.ingest.chunking import split_words
from app.models import Chunk, File, Repository

logger = logging.getLogger(__name__)

Mode = Literal["hybrid", "keyword", "vector"]

CANDIDATES = 50  # how many results each search passes to the merge
RRF_K = 60  # the usual value; larger means the top ranks matter less

# Words that shape a question but say nothing about the code. They are rare in
# code, so BM25 would otherwise treat them as strong clues.
QUESTION_WORDS = frozenset(
    "a an and are as at be by can could did do does explain find for from has have how i in is it "
    "its me my of on or show should tell that the their there these this to use used uses using "
    "was were what when where which who why will with would you".split()
)


@dataclass
class Result:
    chunk: Chunk
    path: str
    score: float
    ranks: dict[str, int] = field(default_factory=dict)  # position in each search, from 1


# BM25 scores a chunk by the query words it contains:
#   idf   rare words count for more than common ones
#   tf    repeats help, but less each time (k1 = 1.2)
#   size  a long chunk needs more matches than a short one (b = 0.75)
# Postgres's own ts_rank has no idf, so 'self' would count as much as 'cookie'.
BM25 = text("""
WITH stats AS (
    SELECT count(*) AS total, avg(length(search_vector)) AS average_size
    FROM chunks WHERE repository_id = :repository_id
),
matches AS (
    SELECT chunks.id, length(search_vector) AS size, word.lexeme,
           cardinality(word.positions) AS tf
    FROM chunks CROSS JOIN LATERAL unnest(search_vector) AS word
    WHERE repository_id = :repository_id
      AND search_vector @@ CAST(:any_word AS tsquery)
      AND word.lexeme = ANY(:words)
),
frequency AS (
    SELECT lexeme, count(*) AS df FROM matches GROUP BY lexeme
)
SELECT matches.id
FROM matches JOIN frequency USING (lexeme) CROSS JOIN stats
GROUP BY matches.id
ORDER BY sum(
    ln(1 + (total - df + 0.5) / (df + 0.5))
    * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * size / average_size))
) DESC, matches.id
LIMIT :limit
""").bindparams(bindparam("words", type_=ARRAY(TEXT)))


def search(
    db: Session, repo: Repository, query: str, mode: Mode = "hybrid", limit: int = 8
) -> tuple[Mode, list[Result]]:
    """Return the mode that was really used, and the best chunks first."""
    rankings: dict[str, list[int]] = {}
    if mode in ("hybrid", "vector"):
        try:
            rankings["vector"] = _vector_ids(db, repo, query)
        except embeddings.EmbeddingError:
            if mode == "vector":
                raise
            # Exact words still work without Google, and that beats an error.
            logger.warning("Vector search is unavailable, using keywords only")
            mode = "keyword"
    if mode in ("hybrid", "keyword"):
        rankings["keyword"] = _keyword_ids(db, repo.id, query)

    scores = merge_rankings(list(rankings.values()))
    best = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))[:limit]
    rows = db.execute(
        select(Chunk, File.path)
        .join(File, File.id == Chunk.file_id)
        .where(Chunk.id.in_(best), Chunk.repository_id == repo.id)
    )
    found = {chunk.id: (chunk, path) for chunk, path in rows}
    return mode, [
        Result(
            *found[chunk_id],
            score=scores[chunk_id],
            ranks={
                name: ids.index(chunk_id) + 1 for name, ids in rankings.items() if chunk_id in ids
            },
        )
        for chunk_id in best
        if chunk_id in found
    ]


def merge_rankings(rankings: list[list[int]]) -> dict[int, float]:
    """Reciprocal Rank Fusion: each list gives a chunk 1 / (60 + its position).

    BM25 scores and vector distances use different scales, so adding them up
    would be meaningless. Positions can be compared, and a chunk that both
    searches like beats one that only a single search likes.
    """
    scores: dict[int, float] = {}
    for ids in rankings:
        for position, chunk_id in enumerate(ids, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (RRF_K + position)
    return scores


def _keyword_ids(db: Session, repository_id: int, query: str) -> list[int]:
    # Postgres cuts up the question exactly as it cut up the code, so the words line up.
    statement = text("SELECT tsvector_to_array(to_tsvector('simple', :words))")
    words = db.scalar(statement, {"words": split_words(query)}) or []
    words = [word for word in words if word not in QUESTION_WORDS] or words
    if not words:
        return []
    # Quoted, so characters in the question can't act as search operators.
    any_word = " | ".join("'" + w.replace("\\", "\\\\").replace("'", "''") + "'" for w in words)
    return list(
        db.scalars(
            BM25,
            {
                "repository_id": repository_id,
                "words": words,
                "any_word": any_word,
                "limit": CANDIDATES,
            },
        )
    )


def _vector_ids(db: Session, repo: Repository, query: str) -> list[int]:
    embedder = embeddings.open_embedder()
    try:
        if repo.embedding_model != embedder.model:
            raise embeddings.EmbeddingError("This repository needs to be indexed again.")
        vector = embedder.embed_query(query)
    finally:
        embedder.close()
    return list(
        db.scalars(
            select(Chunk.id)
            .where(Chunk.repository_id == repo.id)
            .order_by(Chunk.embedding.cosine_distance(vector), Chunk.id)
            .limit(CANDIDATES)
        )
    )
