"""record_study_aid: the student's study grant and housing supplement per month of one year
(user only; ADR-0034, 2; phase 12 D9).

Each month with an amount becomes a confirmed `benefits.study_aid_monthly` fact told by the user,
valid that month; the month's earlier fact is superseded, as every fact command does. An amount
of zero removes the month (its fact is superseded and none written); a month whose amount is
already recorded is left alone, so sending the whole year again writes only what changed. The
benefits are recomputed after commit, which also settles the income limit finding.
"""

from collections.abc import Sequence
from datetime import date
from typing import Annotated, Self

from pydantic import Field, model_validator

from raindeer.commands._case import lock_case_file
from raindeer.commands._facts import fact_ref, new_user_fact, request_recomputation, supersede
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.models import Fact
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.deadlines.calendar import FIRST_YEAR, LAST_YEAR
from raindeer.engines.rules.study_aid import AID
from raindeer.intake.facts import month_bounds


class StudyAidMonthAmount(DomainModel):
    """One month's aid (the study grant and housing supplement together); zero removes it."""

    # The first day of the month.
    month: date
    amount: Money

    @model_validator(mode="after")
    def _possible(self) -> Self:
        if self.month.day != 1:
            raise ValueError("a month is the first day of a month")
        if self.amount < Money.zero():
            raise ValueError("the aid can't be negative")
        return self


class RecordStudyAid(CommandInput):
    """Up to twelve months of one calendar year; months left out keep what is recorded. The
    year's return date falls in the next, so the last year the calendar knows is out."""

    year: Annotated[int, Field(ge=FIRST_YEAR, le=LAST_YEAR - 1)]
    months: Annotated[tuple[StudyAidMonthAmount, ...], Field(max_length=12)]

    @model_validator(mode="after")
    def _months_of_the_year(self) -> Self:
        # Not `min_length=1` on the field: Pydantic counts only the valid items of a tuple, so
        # one bad month would be reported a second time as "too short".
        if not self.months:
            raise ValueError("at least one month is required")
        if any(m.month.year != self.year for m in self.months):
            raise ValueError("a month is outside the year")
        months = [m.month for m in self.months]
        if len(set(months)) != len(months):
            raise ValueError("a month is given more than once")
        return self


@command("record_study_aid", input=RecordStudyAid, actors={ActorKind.USER})
async def record_study_aid(ctx: CommandContext, input: RecordStudyAid) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    facts = FactRepository(ctx.session, ctx.cipher)
    current = _by_month(await facts.list_open_for_update(AID))
    refs: list[ResultRef] = []
    for entry in input.months:
        earlier = current.get(entry.month)
        recorded = _amount(earlier)
        if entry.amount == recorded:
            continue
        if earlier is not None:
            refs += await supersede(ctx, earlier)
        if entry.amount == Money.zero():
            continue
        first, last = month_bounds(entry.month)
        fact = new_user_fact(
            ctx,
            AID,
            MoneyValue(value=entry.amount),
            FactStatus.CONFIRMED,
            valid_from=first,
            valid_to=last,
            supersedes_id=None if earlier is None else earlier.id,
        )
        await facts.add(fact)
        refs.append(fact_ref(fact))
    request_recomputation(ctx)
    return refs


def _by_month(facts: Sequence[Fact]) -> dict[date, Fact]:
    """The confirmed fact of each month; a month has one (a key's month has at most one)."""
    return {
        f.valid_from.replace(day=1): f
        for f in facts
        if f.status is FactStatus.CONFIRMED and f.valid_from is not None
    }


def _amount(fact: Fact | None) -> Money:
    if fact is None:
        return Money.zero()
    if not isinstance(fact.value, MoneyValue):
        raise TypeError(f"{fact.key} is not money")
    return fact.value.value
