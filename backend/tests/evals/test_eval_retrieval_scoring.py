"""The retrieval eval's scoring (task 5.13a): ranks on the wording in force on `as_of`, recall and
MRR per language and stage, the gate and the reranked check."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from raindeer.domain.corpus import Language
from raindeer.evals.retrieval.scoring import QuestionRun, Stage, compute
from raindeer.evals.retrieval.suite import SuiteError, load_suite

TODAY, PAST = uuid4(), uuid4()


def run(
    question_id: str,
    accepted: set[UUID],
    reranked_order: list[UUID],
    *,
    language: Language = Language.FIN,
    reranked: bool = True,
) -> QuestionRun:
    others = [uuid4() for _ in range(3)]
    return QuestionRun(
        question_id=question_id,
        language=language,
        accepted=frozenset(accepted),
        stages={
            Stage.FTS: tuple(others),
            Stage.VECTOR: tuple(reranked_order),
            Stage.FUSED: tuple([*others, *reranked_order]),
            Stage.RERANKED: tuple(reranked_order),
        },
        reranked=reranked,
        labels={id: f"TEST § {n}" for n, id in enumerate(accepted, 1)},
    )


def ranked_at(position: int, accepted: UUID) -> list[UUID]:
    return [*(uuid4() for _ in range(position - 1)), accepted]


def test_the_rank_is_the_first_accepted_wording_and_none_when_absent() -> None:
    other = uuid4()
    found = run("fi-01", {TODAY, other}, [uuid4(), other, TODAY])

    assert found.rank(Stage.RERANKED) == 2
    assert found.rank(Stage.FTS) is None
    assert found.rank(Stage.FUSED) == 5


def test_each_accepted_wording_has_its_own_rank_under_its_label() -> None:
    other = uuid4()
    found = QuestionRun(
        question_id="fi-01",
        language=Language.FIN,
        accepted=frozenset({TODAY, other}),
        stages={stage: (uuid4(), other, TODAY) for stage in Stage},
        reranked=True,
        labels={TODAY: "938/2014 § 35", other: "434/2003 § 49 c"},
    )
    absent = run("fi-02", {TODAY}, [uuid4()])

    assert found.accepted_ranks(Stage.RERANKED) == {"434/2003 § 49 c": 2, "938/2014 § 35": 3}
    assert absent.accepted_ranks(Stage.RERANKED) == {"TEST § 1": None}


def test_a_run_refuses_an_accepted_wording_without_a_label() -> None:
    # The outcomes key on labels: an id there would differ on every ingest.
    with pytest.raises(ValueError, match="fi-01: every accepted wording needs exactly one label"):
        QuestionRun(
            question_id="fi-01",
            language=Language.FIN,
            accepted=frozenset({TODAY, PAST}),
            stages={stage: () for stage in Stage},
            reranked=True,
            labels={TODAY: "938/2014 § 35"},
        )


def test_a_past_question_counts_only_its_wording_in_force_on_as_of() -> None:
    # The same section's wording of today ranks first; the one in force on `as_of` is accepted.
    past = run("fi-07", {PAST}, [TODAY, uuid4(), PAST])

    assert past.rank(Stage.RERANKED) == 3
    assert run("fi-07", {PAST}, [TODAY]).rank(Stage.RERANKED) is None


def test_recall_and_mrr_per_stage_and_language() -> None:
    first, seventh = uuid4(), uuid4()
    metrics = compute(
        [
            run("fi-01", {first}, ranked_at(1, first)),
            run("fi-02", {seventh}, ranked_at(7, seventh)),
            run("sv-01", {first}, ranked_at(2, first), language=Language.SWE),
        ],
        threshold=0.9,
    )

    fin = metrics.scores[Language.FIN][Stage.RERANKED]
    assert fin.questions == 2
    assert fin.recall == {1: 0.5, 5: 0.5, 10: 1.0}
    assert fin.mrr == pytest.approx((1 + 1 / 7) / 2)
    assert metrics.scores[Language.FIN][Stage.FTS].recall == {1: 0.0, 5: 0.0, 10: 0.0}
    swe = metrics.scores[Language.SWE][Stage.RERANKED]
    assert swe.recall == {1: 0.0, 5: 1.0, 10: 1.0}
    assert swe.mrr == 0.5


def test_the_gate_is_finnish_recall_at_5_reranked() -> None:
    hit, miss = uuid4(), uuid4()
    runs = [
        run("fi-01", {hit}, ranked_at(5, hit)),
        run("fi-02", {miss}, ranked_at(6, miss)),
        # Swedish questions are reported, not gated.
        run("sv-01", {miss}, [], language=Language.SWE),
    ]

    assert compute(runs, threshold=0.5).gate.passed is True
    failed = compute(runs, threshold=0.9)
    assert failed.gate.value == 0.5
    assert failed.gate.passed is False
    assert failed.failed


def test_a_question_left_unreranked_fails_the_run_even_when_the_gate_passes() -> None:
    hit = uuid4()
    metrics = compute(
        [
            run("fi-01", {hit}, ranked_at(1, hit)),
            run("fi-02", {hit}, ranked_at(1, hit), reranked=False),
        ],
        threshold=0.9,
    )

    assert metrics.gate.passed is True
    assert metrics.unreranked == ("fi-02",)
    assert metrics.failed


def test_without_finnish_questions_the_gate_is_not_run() -> None:
    hit = uuid4()
    metrics = compute([run("sv-01", {hit}, [hit], language=Language.SWE)], threshold=0.9)

    assert metrics.gate.value is None
    assert metrics.gate.passed is None
    assert not metrics.failed
    assert Language.FIN not in metrics.scores


def test_the_committed_suite_gates_recall_at_5() -> None:
    suite = load_suite()

    # ADR-0021: recall@5 >= 0.9 on the Finnish questions, reranked.
    assert suite.thresholds.recall_at_5_fin_reranked == 0.9


def test_a_malformed_suite_names_the_field(tmp_path: Path) -> None:
    path = tmp_path / "suite.yaml"
    path.write_text("version: v1\nthresholds:\n  recall_at_5_fin_reranked: 2\n", encoding="utf-8")

    with pytest.raises(SuiteError, match=r"thresholds\.recall_at_5_fin_reranked"):
        load_suite(path)
