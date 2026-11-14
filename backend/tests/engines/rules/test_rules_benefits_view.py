"""The Benefits view over the real engine's output, without a database (task 6.8): which steps
are estimates (D15), which decision is the latest, a stale reproduction, and the committed
example `docs/api/examples/benefits-seeded.json`, which this module rebuilds.

Rewrite the example with
`WRITE_EXAMPLES=1 uv run pytest tests/engines/rules/test_rules_benefits_view.py`.
"""

import json
import os
from datetime import UTC, date, datetime
from itertools import count
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from case_support import AT, EVENT, USER, decision
from rules_support import month_inputs, month_of, rule_parameters

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.models import Benefit, Decision
from raindeer.domain.statuses import BenefitStatus
from raindeer.domain.values import Money
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.assess import Assessment, Reproduction, StoredAssessment
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.toimeentulotuki import compute
from raindeer.evals.rules import personas
from raindeer.queries.benefits import (
    BenefitsView,
    CitationKey,
    ReproductionView,
    benefits_view,
    citation_keys,
    latest_decisions,
    trace_view,
)

EXAMPLE = Path(__file__).resolve().parents[4] / "docs" / "api" / "examples" / "benefits-seeded.json"
HA = BenefitCode.HOUSING_ALLOWANCE
CALCULATED, ESTIMATED = "calculated", "estimated"


def _toimeentulotuki_steps(month: str) -> list[tuple[str, str]]:
    inputs = month_inputs(
        month=month,
        municipality="837",
        adults=1,
        children=0,
        rent=700,
        water_separately=False,
        heating_separately=False,
        gross_income={"wages": 600},
    )
    result = compute(inputs, rule_parameters(inputs.month), REFERENCE_TABLES)
    view = trace_view(result.trace, {})
    return [(step.code, step.result.provenance.value) for step in view.steps]


def test_toimeentulotuki_in_its_reviewed_year_is_calculated_throughout() -> None:
    steps = _toimeentulotuki_steps("2026-10")

    assert {provenance for _, provenance in steps} == {CALCULATED}


@pytest.mark.parametrize("month", ["2027-03", "2028-03"])
def test_toimeentulotuki_after_the_parameters_period_is_an_estimate_throughout(
    month: str,
) -> None:
    # The first step reads an assumed parameter, so every later step rests on it, also the
    # housing norm, which reads no parameter (the 2028 norm is 2027's carried forward).
    steps = _toimeentulotuki_steps(month)

    assert [code for code, _ in steps][:2] == [
        "toimeentulotuki.basic_amount_adults",
        "toimeentulotuki.housing_norm",
    ]
    assert {provenance for _, provenance in steps} == {ESTIMATED}


def test_the_example_months_norm_year_decides_a_carried_norm() -> None:
    assert month_of("2027-03").year in REFERENCE_TABLES.housing_norms
    assert month_of("2028-03").year not in REFERENCE_TABLES.housing_norms


def _benefit(code: BenefitCode, stored: StoredAssessment) -> Benefit:
    item = stored.assessment
    return Benefit(
        id=uuid5(NAMESPACE_URL, f"raindeer-test:benefit:{code.value}"),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        benefit_code=code,
        status=item.status,
        amount_monthly=item.amount,
        period=item.period,
        basis=item.basis,
        rules_version=RULES_VERSION,
        trace=stored.model_dump(mode="json"),
    )


def _stored_housing() -> StoredAssessment:
    assessment = personas.PersonaCaseFile("aleksi").assess()
    return StoredAssessment(
        assessment=assessment.benefit(HA),
        reproductions=tuple(r for r in assessment.reproductions if r.benefit is HA),
    )


def test_the_later_period_is_the_latest_decision_when_two_rows_share_a_date() -> None:
    # One letter, two rows: the id order must not decide.
    august = decision(HA, "2026-08-01", "2026-08-31", "455.00", decided=date(2026, 9, 15))
    september = decision(HA, "2026-09-01", "2027-04-30", "412.00", decided=date(2026, 9, 15))
    for rows in ([august, september], [september, august]):
        ordered = sorted(rows, key=lambda d: d.id)
        assert latest_decisions(ordered)[HA].id == september.id
    # A later date still wins over a later period.
    newer = decision(HA, "2026-05-01", None, "400.00", decided=date(2026, 10, 1))
    assert latest_decisions([august, september, newer])[HA].id == newer.id


def _live(reproduction: Reproduction, *, amount: str, corrected: bool = False) -> Decision:
    """The decision row the reproduction is of, as the case file holds it now."""
    row = decision(
        HA,
        "2026-09-01",
        None,
        amount,
        decided=date(2026, 9, 15),
        corrected=(DecisionField.AMOUNT,) if corrected else (),
    )
    return row.evolve(id=reproduction.decision.id)


def _shown(stored: StoredAssessment, live: Decision) -> ReproductionView | None:
    benefit = _benefit(HA, stored)
    view = benefits_view([benefit], [live], {benefit.id: stored}, {})
    return view.benefits[0].reproduction


def test_a_reproduction_is_served_with_the_provenance_of_its_decision_amount() -> None:
    stored = _stored_housing()
    reproduction = stored.reproductions[-1]
    assert reproduction.decision_amount == Money(cents=41_200)

    for corrected, expected in ((False, ProvenanceKind.DOCUMENT), (True, ProvenanceKind.USER)):
        shown = _shown(stored, _live(reproduction, amount="412.00", corrected=corrected))
        assert shown is not None
        assert shown.decision_amount.provenance is expected


def test_a_reproduction_of_an_amount_the_decision_no_longer_has_is_left_out() -> None:
    # The user corrected the amount; the stored reproduction is of the old one until the
    # recomputation job has run.
    stored = _stored_housing()

    assert _shown(stored, _live(stored.reproductions[-1], amount="420.00", corrected=True)) is None


def test_a_reproduction_on_an_assumed_parameter_is_an_estimate() -> None:
    stored = _stored_housing()
    reproduction = stored.reproductions[-1]
    assumptions = {*reproduction.trace.assumptions, Assumption.PARAMETERS_ASSUMED_UNCHANGED}
    estimated = reproduction.evolve(
        trace=reproduction.trace.evolve(assumptions=tuple(sorted(assumptions)))
    )
    stored = StoredAssessment(
        assessment=stored.assessment, reproductions=(*stored.reproductions[:-1], estimated)
    )

    shown = _shown(stored, _live(reproduction, amount="412.00"))

    assert shown is not None and shown.calculated_amount is not None
    assert shown.calculated_amount.provenance is ProvenanceKind.ESTIMATED
    assert shown.decision_amount.provenance is ProvenanceKind.DOCUMENT


# --- The committed example ------------------------------------------------------------------


def _example(monkeypatch: pytest.MonkeyPatch) -> str:
    """Aleksi's three benefits for October 2026 as the view serves them. Every id is a uuid5 of
    a counter or a statute section, so the file is the same each time."""
    numbers = count()
    monkeypatch.setattr(
        personas,
        "new_id",
        lambda: uuid5(NAMESPACE_URL, f"raindeer-test:benefits-seeded:{next(numbers)}"),
    )
    built = personas.PersonaCaseFile("aleksi")
    assessment: Assessment = built.assess(date(2026, 10, 1))
    at = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)
    benefits: list[Benefit] = []
    stored: dict[UUID, StoredAssessment] = {}
    for item in assessment.benefits:
        kept = StoredAssessment(
            assessment=item,
            reproductions=tuple(r for r in assessment.reproductions if r.benefit is item.benefit),
        )
        row = _benefit(item.benefit, kept).evolve(created_at=at, updated_at=at)
        benefits.append(row)
        stored[row.id] = kept
    keys: set[CitationKey] = set()
    for kept in stored.values():
        for trace in (kept.assessment.trace, *(r.trace for r in kept.reproductions)):
            keys |= citation_keys(trace)
    resolved = {key: uuid5(NAMESPACE_URL, f"raindeer-test:{key[0]}:{key[1]}") for key in keys}
    decisions = [d for rows in built.decisions.values() for d in rows]
    view = benefits_view(benefits, decisions, stored, resolved)
    return json.dumps(view.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def test_the_committed_example_is_what_the_view_builds_from_aleksis_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = _example(monkeypatch)
    if os.environ.get("WRITE_EXAMPLES"):
        EXAMPLE.write_text(built, encoding="utf-8")

    assert EXAMPLE.read_text(encoding="utf-8") == built, "rerun with WRITE_EXAMPLES=1"
    view = BenefitsView.model_validate_json(built)
    assert {b.benefit_code: b.status for b in view.benefits} == {
        BenefitCode.YLEISTUKI: BenefitStatus.PAID,
        BenefitCode.HOUSING_ALLOWANCE: BenefitStatus.PAID,
        BenefitCode.TOIMEENTULOTUKI: BenefitStatus.NOT_RELEVANT,
    }
    housing = next(b for b in view.benefits if b.benefit_code is HA)
    # The September row (412 against 0) is the latest of the letter's two.
    assert housing.reproduction is not None
    assert housing.reproduction.month == date(2026, 9, 1)
    assert housing.reproduction.calculated_amount is not None
    assert housing.reproduction.calculated_amount.value == Money.zero()
