"""Obligation recurrence (ADR-0019): the restricted RRULE subset as dates, from `dtstart`."""

from datetime import date, timedelta

import pytest

from raindeer.domain.recurrence import parse_recurrence
from raindeer.engines.deadlines.recurrence import next_occurrence, occurrences

# (rule, dtstart, between, expected occurrences); 2026-10-05 is a Monday.
OCCURRENCES = [
    pytest.param(
        "FREQ=WEEKLY;BYDAY=MO",
        date(2026, 10, 5),
        (date(2026, 10, 5), date(2026, 10, 26)),
        [date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 19), date(2026, 10, 26)],
        id="weekly-on-monday",
    ),
    pytest.param(
        "FREQ=WEEKLY;BYDAY=MO,TH",
        date(2026, 10, 5),
        (date(2026, 10, 5), date(2026, 10, 15)),
        [date(2026, 10, 5), date(2026, 10, 8), date(2026, 10, 12), date(2026, 10, 15)],
        id="weekly-on-two-days",
    ),
    pytest.param(
        "FREQ=WEEKLY",
        date(2026, 10, 7),
        (date(2026, 10, 1), date(2026, 10, 21)),
        [date(2026, 10, 7), date(2026, 10, 14), date(2026, 10, 21)],
        id="weekly-on-dtstart-weekday",
    ),
    pytest.param(
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR",
        date(2026, 10, 9),
        (date(2026, 10, 1), date(2026, 11, 30)),
        [date(2026, 10, 9), date(2026, 10, 23), date(2026, 11, 6), date(2026, 11, 20)],
        id="every-second-week",
    ),
    pytest.param(
        # Weeks start on Monday: from a Wednesday, the Monday of the same week is before dtstart
        # and the next one is two weeks later.
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,FR",
        date(2026, 10, 7),
        (date(2026, 10, 1), date(2026, 10, 31)),
        [date(2026, 10, 9), date(2026, 10, 19), date(2026, 10, 23)],
        id="every-second-week-from-midweek",
    ),
    pytest.param(
        # Sunday ends the Monday week: a Sunday-start week would give 5, 18, 19 October instead.
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,SU",
        date(2026, 10, 5),
        (date(2026, 10, 1), date(2026, 10, 31)),
        [date(2026, 10, 5), date(2026, 10, 11), date(2026, 10, 19), date(2026, 10, 25)],
        id="every-second-week-starts-on-monday",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=15",
        date(2026, 10, 15),
        (date(2026, 10, 1), date(2027, 1, 31)),
        [date(2026, 10, 15), date(2026, 11, 15), date(2026, 12, 15), date(2027, 1, 15)],
        id="monthly-on-the-15th",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=15",
        date(2026, 10, 20),
        (date(2026, 10, 1), date(2026, 12, 31)),
        [date(2026, 11, 15), date(2026, 12, 15)],
        id="monthly-dtstart-after-the-day",
    ),
    pytest.param(
        "FREQ=MONTHLY",
        date(2026, 10, 28),
        (date(2026, 10, 1), date(2027, 1, 31)),
        [date(2026, 10, 28), date(2026, 11, 28), date(2026, 12, 28), date(2027, 1, 28)],
        id="monthly-on-dtstart-day",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=-1",
        date(2026, 12, 31),
        (date(2026, 12, 1), date(2027, 4, 30)),
        [
            date(2026, 12, 31),
            date(2027, 1, 31),
            date(2027, 2, 28),
            date(2027, 3, 31),
            date(2027, 4, 30),
        ],
        id="monthly-last-day-across-february",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=-1",
        date(2028, 1, 31),
        (date(2028, 1, 1), date(2028, 3, 31)),
        [date(2028, 1, 31), date(2028, 2, 29), date(2028, 3, 31)],
        id="monthly-last-day-across-a-leap-february",
    ),
    pytest.param(
        "FREQ=MONTHLY;INTERVAL=3;BYMONTHDAY=1,-1",
        date(2026, 11, 1),
        (date(2026, 11, 1), date(2027, 5, 31)),
        [
            date(2026, 11, 1),
            date(2026, 11, 30),
            date(2027, 2, 1),
            date(2027, 2, 28),
            date(2027, 5, 1),
            date(2027, 5, 31),
        ],
        id="quarterly-first-and-last-day",
    ),
]


@pytest.mark.parametrize(("rule", "dtstart", "between", "expected"), OCCURRENCES)
def test_occurrences(
    rule: str, dtstart: date, between: tuple[date, date], expected: list[date]
) -> None:
    assert occurrences(parse_recurrence(rule), dtstart, between) == tuple(expected)


def test_occurrences_include_both_ends() -> None:
    rule = parse_recurrence("FREQ=WEEKLY;BYDAY=MO")
    monday = date(2026, 10, 12)
    assert occurrences(rule, date(2026, 10, 5), (monday, monday)) == (monday,)


def test_no_occurrences_before_dtstart() -> None:
    rule = parse_recurrence("FREQ=WEEKLY;BYDAY=MO")
    assert occurrences(rule, date(2026, 10, 5), (date(2026, 9, 1), date(2026, 10, 4))) == ()


@pytest.mark.parametrize("dtstart", [date(2027, 1, 29), date(2027, 1, 30), date(2027, 1, 31)])
def test_monthly_without_month_day_refuses_a_start_after_the_28th(dtstart: date) -> None:
    # dateutil would skip the months without that day (February from the 31st and the 30th).
    rule = parse_recurrence("FREQ=MONTHLY")
    with pytest.raises(ValueError, match="BYMONTHDAY"):
        occurrences(rule, dtstart, (dtstart, date(2027, 6, 30)))
    with pytest.raises(ValueError, match="BYMONTHDAY"):
        next_occurrence(rule, dtstart, dtstart)


def test_monthly_with_month_day_may_start_after_the_28th() -> None:
    rule = parse_recurrence("FREQ=MONTHLY;BYMONTHDAY=-1")
    assert next_occurrence(rule, date(2027, 1, 31), date(2027, 1, 31)) == date(2027, 2, 28)


def test_occurrences_refuse_an_inverted_range() -> None:
    rule = parse_recurrence("FREQ=WEEKLY")
    with pytest.raises(ValueError, match="between"):
        occurrences(rule, date(2026, 10, 5), (date(2026, 10, 10), date(2026, 10, 9)))


# (rule, dtstart, after, expected next occurrence)
NEXT = [
    pytest.param(
        "FREQ=WEEKLY;BYDAY=MO",
        date(2026, 10, 5),
        date(2026, 10, 4),
        date(2026, 10, 5),
        id="first-occurrence-on-dtstart",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=-1",
        date(2027, 1, 31),
        date(2027, 1, 30),
        date(2027, 1, 31),
        id="first-month-end-on-dtstart",
    ),
    pytest.param(
        # dtstart isn't on the rule: the first occurrence is the first matching day after it.
        "FREQ=WEEKLY;BYDAY=MO",
        date(2026, 10, 7),
        date(2026, 10, 6),
        date(2026, 10, 12),
        id="first-occurrence-after-a-non-matching-dtstart",
    ),
    pytest.param(
        "FREQ=WEEKLY;BYDAY=MO",
        date(2026, 10, 5),
        date(2026, 10, 5),
        date(2026, 10, 12),
        id="strictly-after",
    ),
    pytest.param(
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR",
        date(2026, 10, 9),
        date(2026, 10, 16),
        date(2026, 10, 23),
        id="every-second-week",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=15",
        date(2026, 10, 15),
        date(2026, 12, 20),
        date(2027, 1, 15),
        id="monthly-across-the-year",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=-1",
        date(2026, 1, 31),
        date(2028, 2, 1),
        date(2028, 2, 29),
        id="month-end-in-a-leap-february",
    ),
    pytest.param(
        "FREQ=MONTHLY;BYMONTHDAY=1",
        date(2026, 11, 1),
        date(2020, 1, 1),
        date(2026, 11, 1),
        id="after-long-before-dtstart",
    ),
]


@pytest.mark.parametrize(("rule", "dtstart", "after", "expected"), NEXT)
def test_next_occurrence(rule: str, dtstart: date, after: date, expected: date) -> None:
    assert next_occurrence(parse_recurrence(rule), dtstart, after) == expected


@pytest.mark.parametrize(
    "rule", ["FREQ=WEEKLY;INTERVAL=3;BYDAY=TU,SU", "FREQ=MONTHLY;BYMONTHDAY=-1"]
)
def test_next_occurrence_walks_the_occurrences(rule: str) -> None:
    parsed = parse_recurrence(rule)
    dtstart = date(2026, 10, 18)
    listed = occurrences(parsed, dtstart, (dtstart, dtstart + timedelta(days=400)))
    walked = [next_occurrence(parsed, dtstart, dtstart - timedelta(days=1))]
    while len(walked) < len(listed):
        walked.append(next_occurrence(parsed, dtstart, walked[-1]))
    assert tuple(walked) == listed
