"""The retrieval eval's recorded outcomes (task 5.13b): what a replay must reproduce."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from raindeer.domain.corpus import Language
from raindeer.evals.retrieval.outcomes import (
    differing,
    outcomes_of,
    read_outcomes,
    write_outcomes,
)
from raindeer.evals.retrieval.scoring import QuestionRun, Stage


def test_a_question_s_outcome_is_its_ranks_by_label_and_whether_it_was_reranked() -> None:
    hit, other = uuid4(), uuid4()
    found = QuestionRun(
        question_id="fi-01",
        language=Language.FIN,
        accepted=frozenset({hit}),
        stages={
            Stage.FTS: (other,),
            Stage.VECTOR: (hit,),
            Stage.FUSED: (other, hit),
            Stage.RERANKED: (hit, other),
        },
        reranked=True,
        labels={hit: "938/2014 § 35"},
    )

    assert outcomes_of([found]) == {
        "fi-01": {
            "ranks": {"fts": None, "vector": 1, "fused": 2, "reranked": 1},
            "accepted": {"938/2014 § 35": {"fts": None, "vector": 1, "fused": 2, "reranked": 1}},
            "reranked": True,
        }
    }


def test_written_outcomes_read_back_and_a_missing_file_reads_empty(tmp_path: Path) -> None:
    path = tmp_path / "retrieval" / "outcomes.json"
    outcomes = {"fi-02": {"reranked": True}, "fi-01": {"reranked": False}}

    assert read_outcomes(path) == {}
    write_outcomes(path, outcomes)

    assert read_outcomes(path) == outcomes
    # Sorted, so a re-recording diffs only where an outcome changed.
    assert list(json.loads(path.read_text(encoding="utf-8"))["outcomes"]) == ["fi-01", "fi-02"]


def test_an_unknown_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "outcomes.json"
    path.write_text('{"format": 99, "outcomes": {}}', encoding="utf-8")

    with pytest.raises(ValueError, match="unknown format 99"):
        read_outcomes(path)


def test_differing_names_changed_missing_and_extra_questions() -> None:
    recorded = {"fi-01": {"reranked": True}, "fi-02": {"reranked": True}}
    replayed = {"fi-01": {"reranked": True}, "fi-02": {"reranked": False}, "fi-03": {}}

    assert differing(replayed, recorded) == ["fi-02", "fi-03"]
    assert differing({"fi-01": {"reranked": True}}, recorded) == ["fi-02"]
