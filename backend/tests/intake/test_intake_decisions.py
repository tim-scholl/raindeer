"""intake/decisions: one proposed decision per period row of a Kela decision (ADR-0016).

A field that failed validation is null in the extraction; it must stay empty on the decision,
and appeal and period are empty when any part of them is missing (task 3.12).
"""

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeliveryMethod
from raindeer.domain.models import AppealInstructions
from raindeer.domain.values import DatePeriod, Money
from raindeer.intake.decisions import ProposedDecision, proposed_decisions

SAMPLE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "samples" / "kela_decision.json").read_text()
)


def _decisions(**changes: Any) -> list[ProposedDecision]:
    payload = copy.deepcopy(SAMPLE) | changes
    return proposed_decisions(KelaDecisionExtraction.model_validate(payload))


def _with_row(index: int, **changes: Any) -> list[ProposedDecision]:
    periods = copy.deepcopy(SAMPLE["periods"])
    periods[index] |= changes
    return _decisions(periods=periods)


def test_one_decision_per_period_row_with_the_shared_fields() -> None:
    first, second = _decisions()

    appeal = AppealInstructions(type=AppealType.RECONSIDERATION, recipient="Kela", period_days=30)
    assert first == ProposedDecision(
        authority=Authority.KELA,
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        decision_date=date(2026, 9, 14),
        sent_date=date(2026, 9, 15),
        delivery_method=DeliveryMethod.POST,
        legal_basis=("Laki yleisestä asumistuesta 938/2014, 10 §",),
        appeal=appeal,
        period=DatePeriod(start=date(2026, 8, 1), end=date(2026, 9, 30)),
        amount=Money(cents=41_230),
        income_basis_monthly=Money(cents=0),
    )
    assert second.period == DatePeriod(start=date(2026, 10, 1), end=None)
    assert (second.amount, second.income_basis_monthly) == (
        Money(cents=28_815),
        Money(cents=120_000),
    )
    assert (second.decision_date, second.appeal) == (first.decision_date, first.appeal)


@pytest.mark.parametrize("field", ["authority", "benefit", "decision_date", "sent_date"])
def test_a_shared_field_that_needs_review_stays_empty_on_every_row(field: str) -> None:
    decisions = _decisions(**{field: None})

    assert [getattr(d, field) for d in decisions] == [None, None]


@pytest.mark.parametrize("part", ["type", "recipient", "period_days"])
def test_an_incomplete_appeal_leaves_the_appeal_empty(part: str) -> None:
    appeal = SAMPLE["appeal"] | {part: None}

    assert [d.appeal for d in _decisions(appeal=appeal)] == [None, None]


def test_a_period_without_a_start_is_empty() -> None:
    decisions = _with_row(0, period={"start": None, "end": "2026-09-30"})

    assert decisions[0].period is None
    assert decisions[0].amount == Money(cents=41_230)
    assert decisions[1].period is not None


def test_a_period_that_needs_review_or_runs_backwards_is_empty() -> None:
    assert _with_row(0, period=None)[0].period is None
    assert _with_row(0, period={"start": "2026-09-30", "end": "2026-08-01"})[0].period is None


def test_a_row_amount_that_needs_review_stays_empty_on_that_row_only() -> None:
    first, second = _with_row(1, amount=None, income_basis_monthly=None)

    assert (second.amount, second.income_basis_monthly) == (None, None)
    assert first.amount == Money(cents=41_230)


def test_no_period_rows_give_no_decisions() -> None:
    assert _decisions(periods=[]) == []
