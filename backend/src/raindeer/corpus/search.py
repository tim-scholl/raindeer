"""The pure steps of `search_corpus` (task 5.10, ADR-0021): the full-text query, reciprocal rank
fusion of the FTS and vector stages, the rerank merge, and the vector order served when the
reranker is unavailable (task 5.17). The stages themselves are database
reads (`CorpusRepository`); `corpus/tools.py` runs them in order.

Each stage ranks section versions, not chunks: a section split into several chunks counts once,
at its best chunk, so the top `k` are `k` different sections.
"""

from collections.abc import Sequence
from uuid import UUID

from pydantic import NonNegativeFloat, PositiveInt

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import SectionKey, SectionVersion, StatuteId

# ADR-0021's parameters, tuned on the retrieval eval (task 5.13b, ADR-0021 amendment 2026-10-29):
# the OR-ed FTS query is noisy past its top 10, and a small k keeps a vector-only hit in the
# rerank window and the fused order close to the stronger vector stage.
RRF_K = 5
FTS_CANDIDATES = 10
VECTOR_CANDIDATES = 50
RERANK_CANDIDATES = 20


class Candidate(DomainModel):
    """A section version a stage found, with the chunk that matched best."""

    section_version_id: UUID
    chunk_id: UUID


class Ranked(DomainModel):
    """A candidate with its rank at each stage, 1 being the best; None where a stage didn't
    return it or didn't run."""

    candidate: Candidate
    score: NonNegativeFloat
    fts: PositiveInt | None
    vector: PositiveInt | None
    fused: PositiveInt
    reranked: PositiveInt | None = None
    rerank_score: float | None = None


class SearchHit(DomainModel):
    statute_id: StatuteId
    section_key: SectionKey
    label: str
    section_version: SectionVersion
    chunk_id: UUID
    chunk_text: str
    ranks: Ranked


class SearchStages(DomainModel):
    """Every stage of one search, for the retrieval eval (task 5.13): each stage's candidates
    best first, and the candidates in the order the hits are served."""

    fts: tuple[Candidate, ...]
    vector: tuple[Candidate, ...]
    # Every candidate of either stage; the first RERANK_CANDIDATES go to the reranker.
    fused: tuple[Ranked, ...]
    # The rerank window reranked or, when `reranked` is False, the first RERANK_CANDIDATES of
    # the fused list in vector order.
    ordered: tuple[Ranked, ...]
    reranked: bool
    # The chunk texts of the window and of `ordered`, by chunk id.
    chunk_texts: dict[UUID, str]


class SearchResult(DomainModel):
    hits: tuple[SearchHit, ...]
    # Whether the reranker ordered the hits: False when it was unavailable (the vector order)
    # or when there was nothing to rerank.
    reranked: bool


def or_query(lexemes: Sequence[str]) -> str | None:
    """A `to_tsquery` text matching any of the query's lexemes; None when there are none.

    `websearch_to_tsquery` ANDs every word, and an everyday question then matches almost no
    section (1 of the 37 eval questions, task 5.10); `ts_rank_cd` still ranks sections with more
    of the words higher."""
    if not lexemes:
        return None
    return " | ".join(_quoted(lexeme) for lexeme in lexemes)


def _quoted(lexeme: str) -> str:
    return "'" + lexeme.replace("\\", "\\\\").replace("'", "''") + "'"


def fuse(fts: Sequence[Candidate], vector: Sequence[Candidate], *, k: int = RRF_K) -> list[Ranked]:
    """Reciprocal rank fusion: each section version scores the sum of 1 / (k + rank) over the
    stages that found it. Ties go to the better best rank, then the lower id; the chunk is the
    one of the stage that ranked it higher (FTS on a tie)."""
    fts_ranks = _ranks(fts, "FTS")
    vector_ranks = _ranks(vector, "vector")
    scored: list[tuple[float, int, UUID, Ranked]] = []
    for id in dict.fromkeys([*fts_ranks, *vector_ranks]):
        in_fts, in_vector = fts_ranks.get(id), vector_ranks.get(id)
        fts_rank = None if in_fts is None else in_fts[0]
        vector_rank = None if in_vector is None else in_vector[0]
        stage_ranks = [rank for rank in (fts_rank, vector_rank) if rank is not None]
        if in_fts is not None and (in_vector is None or in_fts[0] <= in_vector[0]):
            chosen = in_fts[1]
        else:
            assert in_vector is not None
            chosen = in_vector[1]
        score = sum(1 / (k + rank) for rank in stage_ranks)
        ranked = Ranked(candidate=chosen, score=score, fts=fts_rank, vector=vector_rank, fused=1)
        scored.append((-score, min(stage_ranks), id, ranked))
    scored.sort(key=lambda entry: entry[:3])
    return [entry[3].evolve(fused=position) for position, entry in enumerate(scored, 1)]


def _ranks(stage: Sequence[Candidate], name: str) -> dict[UUID, tuple[int, Candidate]]:
    ranks: dict[UUID, tuple[int, Candidate]] = {}
    for rank, found in enumerate(stage, 1):
        if found.section_version_id in ranks:
            raise ValueError(f"the {name} stage returned {found.section_version_id} twice")
        ranks[found.section_version_id] = (rank, found)
    return ranks


def apply_rerank(fused: Sequence[Ranked], scores: Sequence[tuple[int, float]]) -> list[Ranked]:
    """`fused` in the reranker's order. `scores` are (index into `fused`, score), best first,
    as the reranker returns them; a candidate it left out follows in fused order, unranked."""
    if any(not 0 <= index < len(fused) for index, _ in scores):
        raise ValueError("a rerank index is out of range")
    scored = {index for index, _ in scores}
    reranked = [
        fused[index].evolve(reranked=position, rerank_score=score)
        for position, (index, score) in enumerate(scores, 1)
    ]
    return reranked + [ranked for index, ranked in enumerate(fused) if index not in scored]


def vector_order(fused: Sequence[Ranked]) -> list[Ranked]:
    """`fused` in the vector stage's order, then the FTS-only candidates in fused order: served
    when the reranker is unavailable, since the vector stage alone ranks better than the fusion
    (task 5.13b, ADR-0021 amendment 2026-10-30)."""
    by_vector = sorted(
        (ranked for ranked in fused if ranked.vector is not None),
        key=lambda ranked: ranked.vector or 0,
    )
    return by_vector + [ranked for ranked in fused if ranked.vector is None]
