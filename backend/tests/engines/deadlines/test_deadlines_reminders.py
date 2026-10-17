"""The reminder schedule (ADR-0019): 14, 7, 3 and 1 days before the due date at 09:00
Europe/Helsinki, in UTC, without the times already past."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from raindeer.engines.deadlines.reminders import (
    LEAD_DAYS,
    Reminder,
    reminded_due_date,
    reminder_times,
)


def utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_lead_days() -> None:
    assert LEAD_DAYS == (14, 7, 3, 1)


def test_all_four_for_a_far_due_date() -> None:
    # Winter time (UTC+2): 09:00 Helsinki is 07:00 UTC.
    assert reminder_times(date(2026, 12, 15), utc(2026, 11, 1, 12)) == (
        Reminder(lead_days=14, send_at=utc(2026, 12, 1, 7)),
        Reminder(lead_days=7, send_at=utc(2026, 12, 8, 7)),
        Reminder(lead_days=3, send_at=utc(2026, 12, 12, 7)),
        Reminder(lead_days=1, send_at=utc(2026, 12, 14, 7)),
    )


def test_summer_time() -> None:
    # Summer time (UTC+3): 09:00 Helsinki is 06:00 UTC.
    assert reminder_times(date(2026, 7, 20), utc(2026, 6, 1, 0)) == (
        Reminder(lead_days=14, send_at=utc(2026, 7, 6, 6)),
        Reminder(lead_days=7, send_at=utc(2026, 7, 13, 6)),
        Reminder(lead_days=3, send_at=utc(2026, 7, 17, 6)),
        Reminder(lead_days=1, send_at=utc(2026, 7, 19, 6)),
    )


# (due date, now, expected lead days left)
CLOSE = [
    pytest.param(date(2026, 12, 15), utc(2026, 12, 1, 6, 59), (14, 7, 3, 1), id="minute-before-14"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 1, 7), (14, 7, 3, 1), id="exactly-at-14"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 1, 7, 1), (7, 3, 1), id="minute-after-14"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 10, 12), (3, 1), id="five-days-before"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 13, 22), (1,), id="night-before-the-1-day"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 14, 7, 1), (), id="1-day-passed"),
    pytest.param(date(2026, 12, 15), utc(2026, 12, 15, 12), (), id="on-the-due-date"),
    pytest.param(date(2026, 12, 15), utc(2027, 1, 10, 12), (), id="after-the-due-date"),
    # 08:00 UTC is 10:00 in Helsinki: the 3-day reminder (09:00 Helsinki) has gone, though 09:00
    # UTC hasn't come yet.
    pytest.param(date(2026, 12, 15), utc(2026, 12, 12, 8), (1,), id="past-0900-helsinki-not-utc"),
]


@pytest.mark.parametrize(("due", "now", "lead_days"), CLOSE)
def test_only_the_times_not_yet_past(due: date, now: datetime, lead_days: tuple[int, ...]) -> None:
    reminders = reminder_times(due, now)
    assert tuple(r.lead_days for r in reminders) == lead_days
    assert all(r.send_at >= now for r in reminders)


# Clock changes in 2026: summer time from Sunday 29 March (03:00 → 04:00), winter time from
# Sunday 25 October (04:00 → 03:00), both before 09:00 on the day.
CLOCK_CHANGES = [
    pytest.param(
        date(2026, 4, 2),
        {
            14: utc(2026, 3, 19, 7),
            7: utc(2026, 3, 26, 7),
            3: utc(2026, 3, 30, 6),
            1: utc(2026, 4, 1, 6),
        },
        id="march",
    ),
    pytest.param(
        date(2026, 4, 1),
        {
            14: utc(2026, 3, 18, 7),
            7: utc(2026, 3, 25, 7),
            3: utc(2026, 3, 29, 6),
            1: utc(2026, 3, 31, 6),
        },
        id="march-on-the-change-day",
    ),
    pytest.param(
        date(2026, 10, 28),
        {
            14: utc(2026, 10, 14, 6),
            7: utc(2026, 10, 21, 6),
            3: utc(2026, 10, 25, 7),
            1: utc(2026, 10, 27, 7),
        },
        id="october-on-the-change-day",
    ),
    pytest.param(
        date(2026, 10, 30),
        {
            14: utc(2026, 10, 16, 6),
            7: utc(2026, 10, 23, 6),
            3: utc(2026, 10, 27, 7),
            1: utc(2026, 10, 29, 7),
        },
        id="october",
    ),
]


@pytest.mark.parametrize(("due", "expected"), CLOCK_CHANGES)
def test_utc_across_the_clock_changes(due: date, expected: dict[int, datetime]) -> None:
    reminders = reminder_times(due, utc(2026, 1, 1, 0))
    assert {r.lead_days: r.send_at for r in reminders} == expected


def test_send_times_are_utc() -> None:
    reminders = reminder_times(date(2026, 7, 20), utc(2026, 6, 1, 0))
    assert all(r.send_at.utcoffset() == timedelta(0) for r in reminders)


def test_now_in_another_zone_is_the_same_instant() -> None:
    helsinki_summer = timezone(timedelta(hours=3))
    now = datetime(2026, 7, 13, 9, 0, 1, tzinfo=helsinki_summer)  # just after the 7-day send
    assert tuple(r.lead_days for r in reminder_times(date(2026, 7, 20), now)) == (3, 1)


def test_refuses_a_naive_now() -> None:
    with pytest.raises(ValueError, match="time zone"):
        reminder_times(date(2026, 12, 15), datetime(2026, 11, 1, 12))


DUE_DATES = [date(2026, 12, 15), date(2026, 7, 20), *(case.values[0] for case in CLOCK_CHANGES)]


@pytest.mark.parametrize("due", DUE_DATES)
def test_a_reminder_gives_back_its_due_date(due: date) -> None:
    for reminder in reminder_times(due, utc(2026, 1, 1, 0)):
        assert reminded_due_date(reminder.lead_days, reminder.send_at) == due


def test_the_due_date_is_counted_in_helsinki() -> None:
    # 23:30 UTC on 30.11. is already 1.12. in Helsinki.
    assert reminded_due_date(1, utc(2026, 11, 30, 23, 30)) == date(2026, 12, 2)


def test_reminded_due_date_refuses_a_naive_time() -> None:
    with pytest.raises(ValueError, match="time zone"):
        reminded_due_date(1, datetime(2026, 11, 1, 7))
