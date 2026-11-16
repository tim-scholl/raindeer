"""The owner's rating of recorded What if answers (task 11.10a): the eval picks a sample of the
in-scope answers that showed claims, writes them claim by claim with the simulations, estimates and
sources they cite to a sheet the owner fills in, and reads the ratings back into the report while
the recording is unchanged, against its gate (task 11.10b)."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_eval_what_if_metrics import (
    AS_OF,
    _answer,
    _case,
    _catalog_simulation,
    _estimate,
    _on_simulation,
    _referral,
    _run,
)

from raindeer.agents.claims import RunEvidence
from raindeer.domain.chat import ChatErrorCode, ChatFailure
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    Claim,
    ClaimKind,
    ResolvedSlot,
    ShownClaim,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.estimates import Estimate
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.values import Money, MoneyValue
from raindeer.evals.agents.rating import Rating, RatingError, RatingSheet
from raindeer.evals.what_if.metrics import compute
from raindeer.evals.what_if.questions import (
    CatalogCase,
    CombinedCase,
    EstimateCase,
    ReferralCase,
    load_questions,
)
from raindeer.evals.what_if.rating import (
    read_sheet,
    sample,
    score,
    sheet_of,
    write_sheet,
)
from raindeer.evals.what_if.report import RunInfo, report_json, report_markdown
from raindeer.evals.what_if.runs import CaseRun
from raindeer.evals.what_if.suite import load_suite

QUESTIONS = load_questions()
SUITE = load_suite()


def _simulated(id: str) -> CaseRun:
    """An engine case answered with one claim on its expected simulation."""
    case = _case(id, CatalogCase)
    simulation = _catalog_simulation(case)
    claim = _on_simulation(simulation, "simulation.m2.total_difference")
    return _run(case, _answer(claim, simulations=(simulation,)))


def _on_estimate(estimate: Estimate) -> ShownClaim:
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CALCULATION,
            parts=(
                TextRun(text="TEST The share is"),
                ValueSlot(slot="estimate.value", ref=estimate.id),
            ),
            citations=(
                CalculationCitation(result=CalculationResult.ESTIMATE, result_id=estimate.id),
            ),
        ),
        slots=(
            ResolvedSlot(
                slot="estimate.value",
                ref=estimate.id,
                value=MoneyValue(value=estimate.amount),
                unit=SlotUnit.EUR_PER_MONTH,
                provenance=ProvenanceKind.AI_ESTIMATE,
            ),
        ),
    )


def _estimated(id: str) -> CaseRun:
    case = _case(id, EstimateCase)
    estimate = _estimate()
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    evidence.add_estimate("estimate-1", estimate)
    content = _answer(_on_estimate(estimate), estimates=(estimate,))
    return _run(case, content, evidence=evidence)


def _all_engine_runs() -> list[CaseRun]:
    return [_simulated(c.id) for c in QUESTIONS.cases if isinstance(c, CatalogCase)]


def _rated(sheet: RatingSheet, rating: Rating) -> RatingSheet:
    answers = tuple(
        a.model_copy(
            update={"claims": tuple(c.model_copy(update={"rating": rating}) for c in a.claims)}
        )
        for a in sheet.answers
    )
    return sheet.model_copy(update={"answers": answers})


# --- the sample ----------------------------------------------------------------------------------


def test_the_sample_takes_in_scope_answers_with_claims_only() -> None:
    combined = _case("com-01", CombinedCase)
    runs = [
        _simulated("cat-01"),
        _estimated("est-01"),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("cat-02", CatalogCase), ChatFailure(error=ChatErrorCode.AGENT_FAILED)),
        # An answer whose every claim was left out shows nothing to rate.
        _run(combined, _answer(removed=2)),
    ]

    sampled = sample(runs, size=20)

    assert [run.case.id for run in sampled] == ["cat-01", "est-01"]


def test_the_sample_is_capped_picked_by_a_hash_of_the_id_and_sorted() -> None:
    runs = _all_engine_runs()

    first = sample(runs, size=5)
    again = sample(list(reversed(runs)), size=5)

    assert len(first) == 5
    assert [r.case.id for r in first] == [r.case.id for r in again]
    assert [r.case.id for r in first] == sorted(r.case.id for r in first)


# --- the sheet -----------------------------------------------------------------------------------


def test_the_sheet_shows_each_claim_with_its_value_and_the_simulation_it_cites() -> None:
    run = _simulated("cat-01")

    sheet = sheet_of("v1", [run])

    (answer,) = sheet.answers
    assert answer.id == "cat-01"
    assert answer.question == _case("cat-01", CatalogCase).question
    (claim,) = answer.claims
    assert claim.text.startswith("TEST The difference is[")
    assert claim.text.endswith("]")
    assert claim.rating is None
    assert claim.cites == ("simulation 1",)
    simulation = answer.sources["simulation 1"]
    # The months as the person sees them, with the type the engine computed.
    assert "take_job" in simulation
    assert "m2" in simulation
    assert "total difference" in simulation


def test_the_sheet_shows_an_estimate_with_its_working_and_sources() -> None:
    run = _estimated("est-01")

    (answer,) = sheet_of("v1", [run]).answers

    (claim,) = answer.claims
    assert claim.cites == ("estimate 1",)
    working = answer.sources["estimate 1"]
    assert "TEST A child's basic amount" in working
    assert "417.63" in working
    assert "maximum" in working
    assert "the question" in working


def test_a_new_sheet_keeps_the_ratings_of_unchanged_answers_only() -> None:
    kept, changed = _simulated("cat-01"), _simulated("cat-03")
    rated = _rated(sheet_of("v1", [kept, changed]), Rating.SUPPORTED)
    case = _case("cat-03", CatalogCase)
    simulation = _catalog_simulation(case)
    other = _run(
        case,
        _answer(
            # Another value shown: the answer changed since it was rated.
            _on_simulation(simulation, "simulation.m2.total_difference", Money(cents=1)),
            simulations=(simulation,),
        ),
    )

    sheet = sheet_of("v1", [kept, other], previous=rated)

    by_id = {a.id: a for a in sheet.answers}
    assert [c.rating for c in by_id["cat-01"].claims] == [Rating.SUPPORTED]
    assert [c.rating for c in by_id["cat-03"].claims] == [None]


def test_the_sheet_reads_back_as_written(tmp_path: Path) -> None:
    path = tmp_path / "owner-rating.yaml"
    sheet = sheet_of("v1", [_simulated("cat-01"), _estimated("est-01")])

    write_sheet(path, sheet)

    assert read_sheet(path) == sheet
    assert path.read_text(encoding="utf-8").startswith("# TEST")


def test_no_sheet_reads_as_none_and_a_malformed_one_refuses(tmp_path: Path) -> None:
    assert read_sheet(tmp_path / "missing.yaml") is None
    broken = tmp_path / "broken.yaml"
    broken.write_text("suite: v1\nanswers: [{id: cat-01}]\n", encoding="utf-8")

    with pytest.raises(RatingError):
        read_sheet(broken)


# --- the score -----------------------------------------------------------------------------------


def test_the_rating_is_the_share_of_claims_rated_supported_by_language() -> None:
    runs = [_simulated("cat-01"), _simulated("cat-03")]
    sheet = sheet_of("v1", runs)
    first, second = sheet.answers
    partly = second.model_copy(
        update={
            "claims": tuple(c.model_copy(update={"rating": Rating.PARTLY}) for c in second.claims)
        }
    )
    supported = _rated(sheet, Rating.SUPPORTED).answers[0]

    rating = score(sheet.model_copy(update={"answers": (supported, partly)}), runs)

    assert rating.value == 0.5
    assert rating.by_language == {"en": (0, 1), "fi": (1, 1)}
    assert first.language.value == "fi"


def test_an_unrated_claim_or_a_changed_answer_leaves_the_rating_unmeasured() -> None:
    runs = [_simulated("cat-01")]
    sheet = sheet_of("v1", runs)

    unrated = score(sheet, runs)
    stale = score(_rated(sheet, Rating.SUPPORTED), [_simulated("cat-03")])

    assert unrated.value is None
    assert unrated.reason == "1 claim(s) unrated"
    assert stale.value is None
    assert stale.stale == ("cat-01", "cat-03")
    assert score(None, runs).reason is not None
    assert "eval what_if --rating-sheet" in (score(None, runs).reason or "")


# --- the report ----------------------------------------------------------------------------------


def test_the_report_gives_the_rating_against_its_gate() -> None:
    runs = [_simulated("cat-01"), _run(_case("out-01", ReferralCase), _referral("tax"))]
    rating = score(_rated(sheet_of("v1", runs[:1]), Rating.SUPPORTED), sample(runs, size=20))
    info = RunInfo(
        started_at=datetime(2026, 11, 16, 10, tzinfo=UTC),
        suite_version=SUITE.version,
        questions_version=QUESTIONS.version,
        mode="replay",
        gateway=None,
    )
    metrics = compute(SUITE, runs, rating)

    markdown = report_markdown(metrics, runs, info, rating)
    data = report_json(metrics, runs, info, rating)

    assert "## Owner's rating" in markdown
    assert "1 of 1 shown claims" in markdown
    assert "| owner-rated supported | 1.000 | ≥ 0.95 | pass |" in markdown
    assert data["owner_rating"]["value"] == 1.0
    assert data["gates"][-1] == {
        "name": "owner_rated_supported",
        "value": 1.0,
        "threshold": 0.95,
        "at_most": False,
        "passed": True,
    }
    assert not metrics.failed
    # Not read: the gate isn't run, and fails nothing.
    without = compute(SUITE, runs)
    unmeasured = report_markdown(without, runs, replace(info), None)
    assert "not read" in unmeasured
    assert "| owner-rated supported | - | ≥ 0.95 | not run |" in unmeasured
    assert not without.failed
