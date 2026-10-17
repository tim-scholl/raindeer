"""Appeal deadlines from a decision's dates, delivery and appeal instructions (ADR-0018).

1. Sending date: `sent_date`, or the decision date (the earliest it can have been sent).
2. Service: the delivery rule for the method, or the one with the earliest service day.
3. Period: the table's window for the decision; the letter's own days are compared and the
   shorter wins. Without a table row, the letter's days.
4. Due date: the period's last day counted from service (the day of service not counted),
   rolled forward to the next business day.
5. Kind: a reconsideration request or an appeal, from the appeal type.

Every stand-in for a missing or conflicting input is listed as an assumption. A missing date or
method takes the earliest possible value and a table row caps the letter's period, so those
estimates can only be early. Without a row the letter's days are trusted: a letter (or a review)
overstating them gives a later date than the law. Today's date is an argument: the engine has no
clock.
"""

from datetime import date
from enum import StrEnum

from pydantic import JsonValue

from raindeer.domain.base import DomainModel
from raindeer.domain.kinds import AppealType, DeadlineAssumption, DeadlineKind
from raindeer.domain.models import Decision
from raindeer.engines.deadlines.calendar import FIRST_YEAR, LAST_YEAR, add_days, next_business_day
from raindeer.engines.deadlines.rules import (
    LETTER_PERIOD_RULE_ID,
    TABLE_VERSION,
    appeal_window,
    delivery_rule,
    earliest_delivery_rule,
)

_KINDS = {
    AppealType.RECONSIDERATION: DeadlineKind.RECONSIDERATION_REQUEST,
    AppealType.APPEAL: DeadlineKind.APPEAL,
}


class NoDeadlineReason(StrEnum):
    NO_APPEAL_INSTRUCTIONS = "no_appeal_instructions"
    # Neither a sending date nor a decision date.
    NO_DATE = "no_date"
    # The due date is before today.
    PAST_DUE = "past_due"
    # The period ends in a year the calendar doesn't know (`calendar.FIRST_YEAR`-`LAST_YEAR`).
    OUTSIDE_CALENDAR = "outside_calendar"


class NoDeadline(DomainModel):
    reason: NoDeadlineReason
    # The date it would have had; set for `past_due` only.
    due_date: date | None = None


class AppealDeadline(DomainModel):
    kind: DeadlineKind
    due_date: date
    # The window's rule: a table row, or `LETTER_PERIOD_RULE_ID`.
    rule_id: str
    delivery_rule_id: str
    # The sending date used, the deemed day of service, the period in days and its last day
    # before rolling.
    sent_on: date
    served_on: date
    period_days: int
    last_day: date
    # Empty for an exact date; in `DeadlineAssumption` order.
    assumptions: tuple[DeadlineAssumption, ...]
    # Every input, the values used, the assumptions and the table version: enough to recompute
    # the date.
    rule_inputs: dict[str, JsonValue]


def appeal_deadline(decision: Decision, today: date) -> AppealDeadline | NoDeadline:
    """The deadline for appealing `decision`, or why there is none."""
    letter = decision.appeal
    if letter is None:
        return NoDeadline(reason=NoDeadlineReason.NO_APPEAL_INSTRUCTIONS)
    assumptions: set[DeadlineAssumption] = set()

    sent_on = decision.sent_date or decision.decision_date
    if sent_on is None:
        return NoDeadline(reason=NoDeadlineReason.NO_DATE)
    if decision.sent_date is None:
        assumptions.add(DeadlineAssumption.SENT_DATE_FROM_DECISION_DATE)

    if decision.delivery_method is None:
        delivery = earliest_delivery_rule(decision.authority)
        assumptions.add(DeadlineAssumption.SHORTEST_DELIVERY)
    else:
        delivery = delivery_rule(decision.authority, decision.delivery_method)

    window = appeal_window(decision.authority, decision.benefit, letter.type)
    if window is None:
        rule_id, period_days = LETTER_PERIOD_RULE_ID, letter.period_days
        assumptions.add(DeadlineAssumption.LETTER_PERIOD_ONLY)
    else:
        # The shorter period gives the earlier date (rolling forward keeps the order).
        rule_id, period_days = window.id, min(window.days, letter.period_days)
        if letter.period_days != window.days:
            assumptions.add(DeadlineAssumption.LETTER_PERIOD_DIFFERS)

    try:
        served_on = add_days(sent_on, delivery.days_after_sending)
        last_day = add_days(served_on, period_days)
    except OverflowError:  # past `date.max`: the domain bounds neither the dates nor the days
        return NoDeadline(reason=NoDeadlineReason.OUTSIDE_CALENDAR)
    if not FIRST_YEAR <= last_day.year <= LAST_YEAR:
        return NoDeadline(reason=NoDeadlineReason.OUTSIDE_CALENDAR)
    # The last day of LAST_YEAR (31 December 2100) is a Friday, so no roll leaves the calendar.
    due_date = next_business_day(last_day)
    if due_date < today:
        return NoDeadline(reason=NoDeadlineReason.PAST_DUE, due_date=due_date)

    listed = tuple(a for a in DeadlineAssumption if a in assumptions)
    return AppealDeadline(
        kind=_KINDS[letter.type],
        due_date=due_date,
        rule_id=rule_id,
        delivery_rule_id=delivery.id,
        sent_on=sent_on,
        served_on=served_on,
        period_days=period_days,
        last_day=last_day,
        assumptions=listed,
        rule_inputs={
            "table_version": TABLE_VERSION,
            "authority": _value(decision.authority),
            "benefit": _value(decision.benefit),
            "decision_date": _iso(decision.decision_date),
            "sent_date": _iso(decision.sent_date),
            "delivery_method": _value(decision.delivery_method),
            "appeal_type": letter.type.value,
            "letter_period_days": letter.period_days,
            "sent_on": sent_on.isoformat(),
            "delivery_rule_id": delivery.id,
            "served_on": served_on.isoformat(),
            "table_period_days": None if window is None else window.days,
            "period_days": period_days,
            "last_day": last_day.isoformat(),
            # Stored with the deadline, so it says it is an estimate without its card.
            "assumptions": [a.value for a in listed],
        },
    )


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _value(member: StrEnum | None) -> str | None:
    return None if member is None else member.value
