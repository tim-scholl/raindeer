"""The pure search steps (task 5.10, ADR-0021): the OR-ed full-text query, reciprocal rank fusion,
the rerank merge and the vector order served without the reranker (task 5.17). The database
stages and the tools are in test_corpus_tools.py."""

from uuid import UUID

import pytest

from raindeer.corpus.search import (
    RRF_K,
    Candidate,
    apply_rerank,
    fuse,
    or_query,
    vector_order,
)


def candidate(n: int, chunk: int | None = None) -> Candidate:
    return Candidate(section_version_id=UUID(int=n), chunk_id=UUID(int=1000 + (chunk or n)))


A, B, C, D, E = (candidate(n) for n in (1, 2, 3, 4, 5))


# --- or_query ------------------------------------------------------------------------------------


def test_or_query_joins_quoted_lexemes_with_or() -> None:
    assert or_query(["valitu", "asumistu"]) == "'valitu' | 'asumistu'"


def test_or_query_escapes_quotes_and_backslashes() -> None:
    assert or_query(["it's", "a\\b"]) == "'it''s' | 'a\\\\b'"


def test_or_query_of_no_lexemes_is_none() -> None:
    assert or_query([]) is None


# --- fuse ----------------------------------------------------------------------------------------


def test_fuse_scores_by_reciprocal_rank_and_keeps_each_stages_rank() -> None:
    fused = fuse([A, B], [C, B, A])
    assert [f.candidate.section_version_id for f in fused] == [
        A.section_version_id,  # 1/(k+1) + 1/(k+3): 0.2917 at k = 5
        B.section_version_id,  # 2/(k+2): 0.2857
        C.section_version_id,  # 1/(k+1): 0.1667
    ]
    by_id = {f.candidate.section_version_id: f for f in fused}
    assert by_id[A.section_version_id].score == pytest.approx(1 / (RRF_K + 1) + 1 / (RRF_K + 3))
    assert (by_id[A.section_version_id].fts, by_id[A.section_version_id].vector) == (1, 3)
    assert (by_id[C.section_version_id].fts, by_id[C.section_version_id].vector) == (None, 1)
    assert [f.fused for f in fused] == [1, 2, 3]


def test_fuse_breaks_ties_by_best_stage_rank_then_id() -> None:
    # A and D are both first in one stage; B and C both second.
    fused = fuse([D, C], [A, B])
    assert [f.candidate.section_version_id for f in fused] == [
        A.section_version_id,
        D.section_version_id,
        B.section_version_id,
        C.section_version_id,
    ]


def test_fuse_takes_the_chunk_of_the_better_stage() -> None:
    a_other_chunk = candidate(1, chunk=99)
    fused = fuse([B, A], [a_other_chunk])
    assert {f.candidate.section_version_id: f.candidate.chunk_id for f in fused}[
        A.section_version_id
    ] == a_other_chunk.chunk_id


def test_fuse_refuses_a_section_version_twice_in_one_stage() -> None:
    with pytest.raises(ValueError, match="twice"):
        fuse([A, candidate(1, chunk=7)], [])


def test_fuse_of_nothing_is_empty() -> None:
    assert fuse([], []) == []


# --- apply_rerank --------------------------------------------------------------------------------


def test_apply_rerank_orders_by_the_scores_and_sets_the_rerank_rank() -> None:
    fused = fuse([A, B, C], [])
    reranked = apply_rerank(fused, [(2, 0.9), (0, 0.5), (1, 0.1)])
    assert [r.candidate for r in reranked] == [C, A, B]
    assert [(r.fused, r.reranked, r.rerank_score) for r in reranked] == [
        (3, 1, 0.9),
        (1, 2, 0.5),
        (2, 3, 0.1),
    ]


def test_apply_rerank_puts_unscored_candidates_last_in_fused_order() -> None:
    fused = fuse([A, B, C], [])
    reranked = apply_rerank(fused, [(1, 0.4)])
    assert [r.candidate for r in reranked] == [B, A, C]
    assert [r.reranked for r in reranked] == [1, None, None]


def test_apply_rerank_refuses_an_index_out_of_range() -> None:
    with pytest.raises(ValueError, match="index"):
        apply_rerank(fuse([A], []), [(1, 0.4)])


# --- vector_order --------------------------------------------------------------------------------


def test_vector_order_ranks_vector_hits_by_vector_rank_then_fts_only_ones_in_fused_order() -> None:
    fused = fuse([A, B, C, E], [D, C, B])
    assert [r.candidate for r in fused] == [B, C, A, D, E]
    assert [r.candidate for r in vector_order(fused)] == [D, C, B, A, E]


def test_vector_order_keeps_each_stages_rank() -> None:
    fused = fuse([A, B, C], [D, C, B])
    ordered = vector_order(fused)
    assert sorted(ordered, key=lambda r: r.fused) == fused
    assert all(r.reranked is None for r in ordered)


def test_vector_order_of_nothing_is_empty() -> None:
    assert vector_order([]) == []
