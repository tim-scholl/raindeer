"""The Finnish calendar for deadlines (ADR-0018).

Public holiday dates come from the `holidays` package; the days a deadline can't end on are ours,
from the act on counting statutory periods (150/1930 § 5, `sources.DEADLINE_HOLIDAYS`):
Saturdays, Sundays and the named days below. A period counted in days doesn't count its start
day (§ 2, `sources.COUNTING_RULE`); one counted in months ends on the same day of the month
(1182/71 art. 3(2)(c), `sources.EU_MONTH_PERIOD`, for the GDPR's reply period).
"""

from collections.abc import Mapping
from datetime import date, timedelta
from functools import cache
from types import MappingProxyType

import holidays
from dateutil.relativedelta import relativedelta

# Ascension Day was on the Saturday before until 1991 (Almanac Office, University of Helsinki),
# which the package doesn't follow; 1992 is the first year both agree (owner, 2026-10-16).
FIRST_YEAR = 1992
LAST_YEAR = 2100

# The named days of § 5 as the package names them: the church holidays (pyhäpäivät besides
# Sundays), Independence Day, May Day, Midsummer Eve and Christmas Eve.
DEADLINE_HOLIDAY_NAMES = frozenset(
    {
        "Uudenvuodenpäivä",
        "Loppiainen",
        "Pitkäperjantai",
        "Pääsiäispäivä",
        "Toinen pääsiäispäivä",
        "Vappu",
        "Helatorstai",
        "Helluntaipäivä",
        "Juhannusaatto",
        "Juhannuspäivä",
        "Pyhäinpäivä",
        "Itsenäisyyspäivä",
        "Jouluaatto",
        "Joulupäivä",
        "Tapaninpäivä",
    }
)

_SATURDAY = 5
_NAME_SEPARATOR = "; "


@cache
def finnish_holidays(year: int) -> Mapping[date, str]:
    """The public holidays of `year` with their Finnish names, read-only.

    Refuses a year outside FIRST_YEAR-LAST_YEAR rather than guess.
    """
    if not FIRST_YEAR <= year <= LAST_YEAR:
        raise ValueError(f"holidays are known for {FIRST_YEAR}-{LAST_YEAR}, not {year}")
    # `Finland.__init__` has no annotations (holidays 0.106); the mapping it builds is typed.
    days = holidays.Finland(years=year, language="fi")  # type: ignore[no-untyped-call]
    return MappingProxyType(dict(days))


def holiday_names(day: date) -> frozenset[str]:
    """The names of the holidays on `day`: the package joins two on one day with "; " (Ascension
    Day on May Day, 2008)."""
    name = finnish_holidays(day.year).get(day)
    return frozenset(name.split(_NAME_SEPARATOR)) if name else frozenset()


def is_deadline_holiday(day: date) -> bool:
    """Whether a deadline ending on `day` moves to the next business day (150/1930 § 5)."""
    names = holiday_names(day)  # first, so a year outside the range is refused on a weekend too
    return day.weekday() >= _SATURDAY or not names.isdisjoint(DEADLINE_HOLIDAY_NAMES)


def next_business_day(day: date) -> date:
    """`day` itself if a deadline can end on it, otherwise the first later day that can."""
    while is_deadline_holiday(day):
        day += timedelta(days=1)
    return day


def add_days(day: date, days: int) -> date:
    """The last day of a period of `days` days after `day`; `day` itself isn't counted
    (150/1930 § 2). Not rolled: apply `next_business_day` to the result."""
    if days < 0:
        raise ValueError(f"a period can't be negative: {days} days")
    return day + timedelta(days=days)


def add_months(day: date, months: int) -> date:
    """The last day of a period of `months` months after `day`: the same day of the month, or
    the month's last day if it has none (1182/71 art. 3(2)(c)). Not rolled: apply
    `next_business_day` to the result."""
    if months < 0:
        raise ValueError(f"a period can't be negative: {months} months")
    return day + relativedelta(months=months)
