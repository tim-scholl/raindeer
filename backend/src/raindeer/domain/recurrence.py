"""The restricted RRULE grammar of obligations (ADR-0019).

`FREQ=WEEKLY|MONTHLY`, `INTERVAL` (1 to 12), `BYDAY` (weekly; weekday codes, no ordinals) and
`BYMONTHDAY` (monthly; 1 to 28 or -1). No `COUNT`, `UNTIL` or times: occurrences are dates, from
the obligation's `dtstart`. Only the key/value grammar is parsed here; the deadline engine turns
a parsed rule into occurrences (task 4.4).
"""

import re
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator

from raindeer.domain.base import DomainModel


class Frequency(StrEnum):
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


class Weekday(StrEnum):
    MO = "MO"
    TU = "TU"
    WE = "WE"
    TH = "TH"
    FR = "FR"
    SA = "SA"
    SU = "SU"


MAX_INTERVAL = 12

_INTERVAL = re.compile(r"[1-9][0-9]?")
# 1 to 28 or -1: every month has the day.
_MONTH_DAY = re.compile(r"-1|[1-9]|1[0-9]|2[0-8]")


class RecurrenceRule(DomainModel):
    frequency: Frequency
    interval: int = 1
    by_day: tuple[Weekday, ...] = ()
    by_month_day: tuple[int, ...] = ()


def parse_recurrence(text: str) -> RecurrenceRule:
    """Raises `ValueError` naming the part of `text` outside the grammar."""
    parts = _key_values(text)
    unknown = sorted(set(parts) - {"FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY"})
    if unknown:
        raise ValueError(f"recurrence: {', '.join(unknown)} not allowed")
    if "FREQ" not in parts:
        raise ValueError("recurrence: FREQ is required")
    try:
        frequency = Frequency(parts["FREQ"])
    except ValueError:
        raise ValueError("recurrence: FREQ must be WEEKLY or MONTHLY") from None
    interval = 1
    if "INTERVAL" in parts:
        value = parts["INTERVAL"]
        if not _INTERVAL.fullmatch(value) or int(value) > MAX_INTERVAL:
            raise ValueError(f"recurrence: INTERVAL must be 1 to {MAX_INTERVAL}")
        interval = int(value)
    by_day: tuple[Weekday, ...] = ()
    if "BYDAY" in parts:
        if frequency is not Frequency.WEEKLY:
            raise ValueError("recurrence: BYDAY only with FREQ=WEEKLY")
        by_day = tuple(_weekday(value) for value in _list("BYDAY", parts["BYDAY"]))
    by_month_day: tuple[int, ...] = ()
    if "BYMONTHDAY" in parts:
        if frequency is not Frequency.MONTHLY:
            raise ValueError("recurrence: BYMONTHDAY only with FREQ=MONTHLY")
        by_month_day = tuple(
            _month_day(value) for value in _list("BYMONTHDAY", parts["BYMONTHDAY"])
        )
    return RecurrenceRule(
        frequency=frequency, interval=interval, by_day=by_day, by_month_day=by_month_day
    )


def _key_values(text: str) -> dict[str, str]:
    parts: dict[str, str] = {}
    for part in text.split(";"):
        if not part:
            raise ValueError("recurrence: empty part")
        key, separator, value = part.partition("=")
        if not separator:
            raise ValueError(f"recurrence: {part!r} is not KEY=VALUE")
        if key in parts:
            raise ValueError(f"recurrence: {key} more than once")
        parts[key] = value
    return parts


def _list(key: str, value: str) -> list[str]:
    values = value.split(",")
    if any(not item for item in values):
        raise ValueError(f"recurrence: {key} has an empty value")
    if len(set(values)) != len(values):
        raise ValueError(f"recurrence: a {key} value more than once")
    return values


def _weekday(value: str) -> Weekday:
    try:
        return Weekday(value)
    except ValueError:
        raise ValueError("recurrence: BYDAY takes MO, TU, WE, TH, FR, SA or SU") from None


def _month_day(value: str) -> int:
    if not _MONTH_DAY.fullmatch(value):
        raise ValueError("recurrence: BYMONTHDAY takes 1 to 28 or -1")
    return int(value)


def _validate(text: str) -> str:
    parse_recurrence(text)
    return text


# An obligation's recurrence, kept as written.
Recurrence = Annotated[str, AfterValidator(_validate)]
