"""The restricted RRULE grammar of obligations (ADR-0019): a table of accepted and refused rules."""

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.recurrence import (
    Frequency,
    Recurrence,
    RecurrenceRule,
    Weekday,
    parse_recurrence,
)

RECURRENCE = TypeAdapter(Recurrence)

ACCEPTED: dict[str, RecurrenceRule] = {
    "FREQ=WEEKLY": RecurrenceRule(frequency=Frequency.WEEKLY),
    "FREQ=MONTHLY": RecurrenceRule(frequency=Frequency.MONTHLY),
    "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH": RecurrenceRule(
        frequency=Frequency.WEEKLY, interval=2, by_day=(Weekday.MO, Weekday.TH)
    ),
    "FREQ=WEEKLY;BYDAY=SU": RecurrenceRule(frequency=Frequency.WEEKLY, by_day=(Weekday.SU,)),
    "FREQ=MONTHLY;BYMONTHDAY=1": RecurrenceRule(frequency=Frequency.MONTHLY, by_month_day=(1,)),
    "FREQ=MONTHLY;BYMONTHDAY=28": RecurrenceRule(frequency=Frequency.MONTHLY, by_month_day=(28,)),
    "FREQ=MONTHLY;BYMONTHDAY=-1": RecurrenceRule(frequency=Frequency.MONTHLY, by_month_day=(-1,)),
    "FREQ=MONTHLY;BYMONTHDAY=1,15": RecurrenceRule(
        frequency=Frequency.MONTHLY, by_month_day=(1, 15)
    ),
    "FREQ=MONTHLY;INTERVAL=12": RecurrenceRule(frequency=Frequency.MONTHLY, interval=12),
    # Key order is free, as in RFC 5545.
    "INTERVAL=3;FREQ=MONTHLY": RecurrenceRule(frequency=Frequency.MONTHLY, interval=3),
}

REFUSED: dict[str, str] = {
    "": "empty",
    "FREQ=DAILY": "FREQ",
    "FREQ=YEARLY": "FREQ",
    "FREQ=weekly": "FREQ",
    "freq=WEEKLY": "not allowed",
    "INTERVAL=2": "FREQ",
    "FREQ=WEEKLY;COUNT=5": "not allowed",
    "FREQ=WEEKLY;UNTIL=20271231": "not allowed",
    "FREQ=WEEKLY;BYHOUR=9": "not allowed",
    "FREQ=WEEKLY;BYMINUTE=30": "not allowed",
    "FREQ=WEEKLY;BYSECOND=0": "not allowed",
    "FREQ=WEEKLY;WKST=MO": "not allowed",
    "FREQ=MONTHLY;BYSETPOS=1": "not allowed",
    "FREQ=WEEKLY;DTSTART=20261016": "not allowed",
    "FREQ=WEEKLY;FREQ=MONTHLY": "more than once",
    "FREQ=WEEKLY;": "empty",
    "FREQ=WEEKLY;;BYDAY=MO": "empty",
    "FREQ": "KEY=VALUE",
    "FREQ=WEEKLY;BYDAY": "KEY=VALUE",
    "FREQ=WEEKLY;INTERVAL=0": "INTERVAL",
    "FREQ=WEEKLY;INTERVAL=13": "INTERVAL",
    "FREQ=WEEKLY;INTERVAL=-1": "INTERVAL",
    "FREQ=WEEKLY;INTERVAL=02": "INTERVAL",
    "FREQ=WEEKLY;INTERVAL=+2": "INTERVAL",
    "FREQ=WEEKLY;INTERVAL=": "INTERVAL",
    "FREQ=WEEKLY;BYDAY=1MO": "BYDAY",
    "FREQ=WEEKLY;BYDAY=-1FR": "BYDAY",
    "FREQ=WEEKLY;BYDAY=mo": "BYDAY",
    "FREQ=WEEKLY;BYDAY=MO,MO": "more than once",
    "FREQ=WEEKLY;BYDAY=MO,": "BYDAY",
    "FREQ=WEEKLY;BYDAY=": "BYDAY",
    "FREQ=MONTHLY;BYDAY=MO": "BYDAY",
    "FREQ=WEEKLY;BYMONTHDAY=1": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=0": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=29": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=31": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=-2": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=01": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY= 1": "BYMONTHDAY",
    "FREQ=MONTHLY;BYMONTHDAY=1,1": "more than once",
    "FREQ=MONTHLY;BYMONTHDAY=": "BYMONTHDAY",
    "FREQ=WEEKLY ": "FREQ",
}


@pytest.mark.parametrize(("text", "expected"), ACCEPTED.items(), ids=list(ACCEPTED))
def test_accepted_rules(text: str, expected: RecurrenceRule) -> None:
    assert parse_recurrence(text) == expected
    # The type keeps the text as written.
    assert RECURRENCE.validate_python(text) == text


@pytest.mark.parametrize(("text", "reason"), REFUSED.items(), ids=list(REFUSED))
def test_refused_rules(text: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        parse_recurrence(text)
    with pytest.raises(ValidationError):
        RECURRENCE.validate_python(text)


def test_defaults() -> None:
    rule = parse_recurrence("FREQ=WEEKLY")
    assert (rule.interval, rule.by_day, rule.by_month_day) == (1, (), ())


def test_weekday_codes() -> None:
    assert [day.value for day in Weekday] == ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
