"""The reminder schedule of a due date (ADR-0019).

A reminder goes out `LEAD_DAYS` before the due date at `SEND_TIME` Europe/Helsinki, and is stored
in UTC, so its UTC hour follows the clock changes. Times already past when the reminders are
scheduled are left out. The current time is an argument: engines don't read the clock.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

HELSINKI = ZoneInfo("Europe/Helsinki")
LEAD_DAYS = (14, 7, 3, 1)
SEND_TIME = time(9)


@dataclass(frozen=True, slots=True)
class Reminder:
    lead_days: int
    send_at: datetime  # UTC


def reminder_times(due_date: date, now: datetime) -> tuple[Reminder, ...]:
    """The reminders for `due_date` sent at `now` or later, earliest first.

    `now` must carry a time zone; a reminder due exactly at `now` is kept.
    """
    if now.utcoffset() is None:
        raise ValueError("reminders: now needs a time zone")
    reminders = []
    for lead_days in LEAD_DAYS:
        day = due_date - timedelta(days=lead_days)
        send_at = datetime.combine(day, SEND_TIME, tzinfo=HELSINKI).astimezone(UTC)
        if send_at >= now:
            reminders.append(Reminder(lead_days=lead_days, send_at=send_at))
    return tuple(reminders)


def reminded_due_date(lead_days: int, send_at: datetime) -> date:
    """The due date a reminder sent `lead_days` before it at `send_at` is for: the inverse of
    `reminder_times`, counted on the Helsinki date of `send_at`."""
    if send_at.utcoffset() is None:
        raise ValueError("reminders: send_at needs a time zone")
    return send_at.astimezone(HELSINKI).date() + timedelta(days=lead_days)
