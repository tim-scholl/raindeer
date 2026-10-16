"""Income cross-check (ADR-0016): a decision's income basis against the confirmed income.

For every active decision with an income basis and a period, each month the period touches is
compared with the user's confirmed income facts for that month: earned and other gross income
added up. A month without any confirmed income fact is skipped, not read as zero; within a
compared month, a key without a fact counts as zero. A difference beyond the tolerance is a
mismatch. Which month an income belongs to is the fact's month (the payment date, task 3.2
specs). These rules and the tolerance are listed under "Needs owner review" (task 3.13).
"""

import calendar
from collections.abc import Iterable
from datetime import date
from uuid import UUID

from raindeer.domain.base import DomainModel
from raindeer.domain.fact_keys import fact_month
from raindeer.domain.models import Decision, Fact
from raindeer.domain.statuses import DecisionStatus, FactStatus
from raindeer.domain.values import DatePeriod, Money, MoneyValue

INCOME_KEYS = frozenset({"income.earned_monthly_gross", "income.other_monthly"})

# Owner, 2026-10-13 (task 3.13): a difference worth showing, not the point at which Kela
# revises a decision; no legal source. Strictly more than this is a mismatch.
TOLERANCE = Money(cents=5_000)


class Mismatch(DomainModel):
    decision_id: UUID
    # One calendar month.
    month: DatePeriod
    expected: Money
    observed: Money
    # The confirmed income facts behind `observed`, by key.
    fact_ids: tuple[UUID, ...]


def cross_check(
    decisions: Iterable[Decision], facts: Iterable[Fact], tolerance: Money = TOLERANCE
) -> tuple[Mismatch, ...]:
    """The mismatches, by decision in the given order, then by month."""
    incomes = _incomes_by_month(facts)
    mismatches: list[Mismatch] = []
    for decision in decisions:
        expected = decision.income_basis_monthly
        period = decision.period
        if decision.status is not DecisionStatus.ACTIVE or expected is None or period is None:
            continue
        for month in sorted(incomes, key=lambda month: month.start):
            if not _touches(period, month):
                continue
            month_facts = sorted(incomes[month], key=lambda fact: fact.key)
            observed = sum((_amount(fact) for fact in month_facts), Money.zero())
            if abs(observed.cents - expected.cents) > tolerance.cents:
                mismatches.append(
                    Mismatch(
                        decision_id=decision.id,
                        month=month,
                        expected=expected,
                        observed=observed,
                        fact_ids=tuple(fact.id for fact in month_facts),
                    )
                )
    return tuple(mismatches)


def _incomes_by_month(facts: Iterable[Fact]) -> dict[DatePeriod, list[Fact]]:
    by_month: dict[DatePeriod, list[Fact]] = {}
    for fact in facts:
        if fact.status is not FactStatus.CONFIRMED or fact.key not in INCOME_KEYS:
            continue
        start = fact_month(fact.key, fact.valid_from)
        assert start is not None  # income keys are periodic
        month_facts = by_month.setdefault(_calendar_month(start), [])
        if any(other.key == fact.key for other in month_facts):
            # The fact commands keep one confirmed fact per key and month (ADR-0016).
            raise ValueError(f"two confirmed {fact.key} facts for one month")
        month_facts.append(fact)
    return by_month


def _calendar_month(start: date) -> DatePeriod:
    last_day = calendar.monthrange(start.year, start.month)[1]
    return DatePeriod(start=start, end=start.replace(day=last_day))


def _touches(period: DatePeriod, month: DatePeriod) -> bool:
    assert month.end is not None
    return period.start <= month.end and (period.end is None or period.end >= month.start)


def _amount(fact: Fact) -> Money:
    if not isinstance(fact.value, MoneyValue):
        raise ValueError(f"{fact.key} holds no amount")
    return fact.value.value
