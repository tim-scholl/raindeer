"""The income cross-check engine: a decision's income basis against the confirmed income facts
for the months of its period (ADR-0016). Amounts and periods are TEST values."""

import calendar
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import pytest

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Authority, BenefitCode
from raindeer.domain.models import Decision, Fact
from raindeer.domain.statuses import DecisionStatus, FactStatus
from raindeer.domain.values import DatePeriod, Money, MoneyValue
from raindeer.engines.crosscheck import TOLERANCE, Mismatch, cross_check

EARNED = "income.earned_monthly_gross"
OTHER = "income.other_monthly"
RENT = "housing.rent_monthly"
USER = new_id()
EVENT = new_id()
AT = datetime(2026, 10, 13, 12, 0, tzinfo=UTC)


def _month(text: str) -> DatePeriod:
    """'2026-09' as the calendar month it names."""
    year, month = (int(part) for part in text.split("-"))
    return DatePeriod(
        start=date(year, month, 1), end=date(year, month, calendar.monthrange(year, month)[1])
    )


@dataclass(frozen=True)
class D:
    """A decision in a table case: its period ('2026-09-01', None for open-ended), basis in
    cents, and status."""

    start: str | None
    end: str | None
    basis: int | None
    status: DecisionStatus = DecisionStatus.ACTIVE


@dataclass(frozen=True)
class F:
    """A fact in a table case: key, month ('2026-09'), cents and status."""

    key: str
    month: str
    cents: int
    status: FactStatus = FactStatus.CONFIRMED


@dataclass(frozen=True)
class M:
    """An expected mismatch: index of the decision, month, observed cents, indexes of the facts."""

    decision: int
    month: str
    observed: int
    facts: tuple[int, ...]


@dataclass(frozen=True)
class Case:
    decisions: tuple[D, ...]
    facts: tuple[F, ...]
    expected: tuple[M, ...] = field(default=())


def _decision(spec: D) -> Decision:
    period = None
    if spec.start is not None:
        end = date.fromisoformat(spec.end) if spec.end else None
        period = DatePeriod(start=date.fromisoformat(spec.start), end=end)
    return Decision(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        document_id=new_id(),
        authority=Authority.KELA,
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        decision_date=date(2026, 8, 20),
        period=period,
        amount=Money(cents=40_000),
        income_basis_monthly=None if spec.basis is None else Money(cents=spec.basis),
        status=spec.status,
    )


def _fact(spec: F) -> Fact:
    month = _month(spec.month)
    return Fact(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        key=spec.key,
        value=MoneyValue(value=Money(cents=spec.cents)),
        valid_from=month.start,
        valid_to=month.end,
        status=spec.status,
        source_type=ProvenanceKind.USER,
    )


SEPT = ("2026-09-01", "2027-04-30")

CASES = {
    "equal": Case((D(*SEPT, 165_000),), (F(EARNED, "2026-09", 165_000),)),
    "above, within the tolerance": Case((D(*SEPT, 165_000),), (F(EARNED, "2026-09", 169_999),)),
    "exactly the tolerance is within": Case((D(*SEPT, 165_000),), (F(EARNED, "2026-09", 170_000),)),
    "a cent above the tolerance": Case(
        (D(*SEPT, 165_000),),
        (F(EARNED, "2026-09", 170_001),),
        (M(0, "2026-09", 170_001, (0,)),),
    ),
    "below by more than the tolerance": Case(
        (D(*SEPT, 165_000),),
        (F(EARNED, "2026-09", 81_250),),
        (M(0, "2026-09", 81_250, (0,)),),
    ),
    "no income for any month": Case((D(*SEPT, 165_000),), ()),
    "a month without income is skipped, not zero": Case(
        (D(*SEPT, 165_000),),
        (F(EARNED, "2026-09", 120_000), F(EARNED, "2026-11", 165_000)),
        (M(0, "2026-09", 120_000, (0,)),),
    ),
    "a reported zero is compared": Case(
        (D(*SEPT, 165_000),), (F(EARNED, "2026-09", 0),), (M(0, "2026-09", 0, (0,)),)
    ),
    "several months, one finding each": Case(
        (D(*SEPT, 165_000),),
        (F(EARNED, "2026-10", 100_000), F(EARNED, "2026-09", 120_000)),
        (M(0, "2026-09", 120_000, (1,)), M(0, "2026-10", 100_000, (0,))),
    ),
    "earned and other income add up": Case(
        (D(*SEPT, 165_000),),
        (F(OTHER, "2026-09", 59_760), F(EARNED, "2026-09", 81_250)),
        (M(0, "2026-09", 141_010, (1, 0)),),
    ),
    "the sum is within the tolerance": Case(
        (D(*SEPT, 165_000),), (F(EARNED, "2026-09", 100_000), F(OTHER, "2026-09", 60_000))
    ),
    "a decision without an income basis": Case((D(*SEPT, None),), (F(EARNED, "2026-09", 81_250),)),
    "a decision without a period": Case((D(None, None, 165_000),), (F(EARNED, "2026-09", 0),)),
    "a proposed decision": Case(
        (D(*SEPT, 165_000, DecisionStatus.PROPOSED),), (F(EARNED, "2026-09", 0),)
    ),
    "a superseded decision": Case(
        (D(*SEPT, 165_000, DecisionStatus.SUPERSEDED),), (F(EARNED, "2026-09", 0),)
    ),
    "a dismissed decision": Case(
        (D(*SEPT, 165_000, DecisionStatus.DISMISSED),), (F(EARNED, "2026-09", 0),)
    ),
    "only confirmed facts count": Case(
        (D(*SEPT, 165_000),),
        (
            F(EARNED, "2026-09", 0, FactStatus.PROPOSED),
            F(EARNED, "2026-10", 0, FactStatus.SUPERSEDED),
            F(EARNED, "2026-11", 0, FactStatus.DISMISSED),
        ),
    ),
    "other keys are not income": Case((D(*SEPT, 165_000),), (F(RENT, "2026-09", 60_000),)),
    "a period crossing a year": Case(
        (D("2026-12-01", "2027-01-31", 100_000),),
        (
            F(EARNED, "2026-11", 0),
            F(EARNED, "2026-12", 0),
            F(EARNED, "2027-01", 20_000),
            F(EARNED, "2027-02", 0),
        ),
        (M(0, "2026-12", 0, (1,)), M(0, "2027-01", 20_000, (2,))),
    ),
    "a month the period touches in part counts": Case(
        (D("2026-09-15", "2026-10-10", 100_000),),
        (F(EARNED, "2026-08", 0), F(EARNED, "2026-09", 0), F(EARNED, "2026-10", 0)),
        (M(0, "2026-09", 0, (1,)), M(0, "2026-10", 0, (2,))),
    ),
    "an open-ended period runs on": Case(
        (D("2026-05-01", None, 100_000),),
        (F(EARNED, "2026-04", 0), F(EARNED, "2027-03", 0)),
        (M(0, "2027-03", 0, (1,)),),
    ),
    "each decision row is checked against its own months": Case(
        # Aleksi's revised housing allowance: August matches, September doesn't (task 3.3).
        (D("2026-08-01", "2026-08-31", 90_500), D(*SEPT, 165_000)),
        (F(EARNED, "2026-08", 90_500), F(EARNED, "2026-09", 81_250), F(OTHER, "2026-09", 59_760)),
        (M(1, "2026-09", 141_010, (1, 2)),),
    ),
    "overlapping decisions each get their own": Case(
        (D("2026-09-01", None, 165_000), D(*SEPT, 150_000)),
        (F(EARNED, "2026-09", 100_000),),
        (M(0, "2026-09", 100_000, (0,)), M(1, "2026-09", 100_000, (0,))),
    ),
}


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_cross_check(case: Case) -> None:
    decisions = [_decision(spec) for spec in case.decisions]
    facts = [_fact(spec) for spec in case.facts]

    result = cross_check(decisions, facts)

    expected = tuple(
        Mismatch(
            decision_id=decisions[m.decision].id,
            month=_month(m.month),
            expected=_basis(decisions[m.decision]),
            observed=Money(cents=m.observed),
            fact_ids=tuple(facts[i].id for i in m.facts),
        )
        for m in case.expected
    )
    assert result == expected


def _basis(decision: Decision) -> Money:
    assert decision.income_basis_monthly is not None
    return decision.income_basis_monthly


def test_the_default_tolerance_is_fifty_euros_a_month() -> None:
    # Owner, 2026-10-13 (task 3.13): no legal source; listed under "Needs owner review".
    assert Money(cents=5_000) == TOLERANCE


def test_the_tolerance_is_a_parameter() -> None:
    decision = _decision(D(*SEPT, 165_000))
    fact = _fact(F(EARNED, "2026-09", 160_000))

    assert cross_check([decision], [fact]) == ()
    (mismatch,) = cross_check([decision], [fact], tolerance=Money(cents=0))
    assert mismatch.observed == Money(cents=160_000)


def test_two_confirmed_facts_for_one_key_and_month_are_refused() -> None:
    # At most one confirmed fact per key and month (ADR-0016); summing both would be wrong.
    facts = [_fact(F(EARNED, "2026-09", 1)), _fact(F(EARNED, "2026-09", 2))]

    with pytest.raises(ValueError, match="one month"):
        cross_check([_decision(D(*SEPT, 165_000))], facts)
