"""Obligation occurrences from the restricted RRULE (ADR-0019), over `dateutil.rrule`.

The rule is parsed by `domain.recurrence`; it is built here field by field rather than through
`rrulestr`, so the grammar has one gate. Occurrences are dates counted from the obligation's
`dtstart`; weeks start on Monday. A `dtstart` the rule doesn't match isn't an occurrence: the
first occurrence is the first matching day on or after it. `INTERVAL` counts from `dtstart`'s
week or month, so every second month on the 15th from 20 October starts on 15 December.
A monthly rule without `BYMONTHDAY` repeats `dtstart`'s day, which dateutil skips in the months
that lack it; like the `Obligation` model, the engine refuses such a rule after the 28th.
Obligation dates aren't rolled to business days (ADR-0019: no legal source for that yet).
"""

from datetime import date, datetime, time

from dateutil.rrule import FR, MO, MONTHLY, SA, SU, TH, TU, WE, WEEKLY, rrule, weekday

from raindeer.domain.recurrence import Frequency, RecurrenceRule, Weekday

_WEEKDAYS: dict[Weekday, weekday] = {
    Weekday.MO: MO,
    Weekday.TU: TU,
    Weekday.WE: WE,
    Weekday.TH: TH,
    Weekday.FR: FR,
    Weekday.SA: SA,
    Weekday.SU: SU,
}


def next_occurrence(rule: RecurrenceRule, dtstart: date, after: date) -> date:
    """The first occurrence strictly after `after`; the first of all with `after` before
    `dtstart`. The rule has no end, so there always is one."""
    found = _rrule(rule, dtstart).after(_midnight(after), inc=False)
    if found is None:  # pragma: no cover - no COUNT or UNTIL in the grammar
        raise ValueError("recurrence: no occurrence after the given date")
    return found.date()


def occurrences(
    rule: RecurrenceRule, dtstart: date, between: tuple[date, date]
) -> tuple[date, ...]:
    """The occurrences from `between[0]` to `between[1]`, both included."""
    start, end = between
    if end < start:
        raise ValueError("recurrence: between ends before it starts")
    found = _rrule(rule, dtstart).between(_midnight(start), _midnight(end), inc=True)
    return tuple(day.date() for day in found)


def _rrule(rule: RecurrenceRule, dtstart: date) -> rrule:
    if rule.frequency is Frequency.MONTHLY and not rule.by_month_day and dtstart.day > 28:
        raise ValueError("recurrence: a monthly rule starting after the 28th needs BYMONTHDAY")
    return rrule(
        WEEKLY if rule.frequency is Frequency.WEEKLY else MONTHLY,
        dtstart=_midnight(dtstart),
        interval=rule.interval,
        wkst=MO,
        byweekday=[_WEEKDAYS[day] for day in rule.by_day] or None,
        bymonthday=list(rule.by_month_day) or None,
    )


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time())
