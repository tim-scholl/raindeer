"""The Finnish calendar for deadlines (ADR-0018): public holidays from the `holidays` package,
the days a deadline can't end on (150/1930 § 5), rolling forward, counting days (§ 2) and
months (1182/71 art. 3(2)(c), task 4.11)."""

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from raindeer.engines.deadlines.calendar import (
    DEADLINE_HOLIDAY_NAMES,
    FIRST_YEAR,
    LAST_YEAR,
    add_days,
    add_months,
    finnish_holidays,
    holiday_names,
    is_deadline_holiday,
    next_business_day,
)
from raindeer.engines.deadlines.sources import (
    COUNTING_RULE,
    DEADLINE_HOLIDAYS,
    EU_MONTH_PERIOD,
    LegalSource,
)

# Checked 2026-10-16 against timeanddate.no, "Merkedager i Finland" 2026-2030 (public holidays,
# the de facto holidays Midsummer Eve and Christmas Eve, and Easter Day and Whit Sunday), and the
# Nager.Date public holiday API for FI; both agree with these dates. Written out so a package
# upgrade that moves a date fails here.
PUBLISHED = {
    2026: {
        date(2026, 1, 1): "Uudenvuodenpäivä",
        date(2026, 1, 6): "Loppiainen",
        date(2026, 4, 3): "Pitkäperjantai",
        date(2026, 4, 5): "Pääsiäispäivä",
        date(2026, 4, 6): "Toinen pääsiäispäivä",
        date(2026, 5, 1): "Vappu",
        date(2026, 5, 14): "Helatorstai",
        date(2026, 5, 24): "Helluntaipäivä",
        date(2026, 6, 19): "Juhannusaatto",
        date(2026, 6, 20): "Juhannuspäivä",
        date(2026, 10, 31): "Pyhäinpäivä",
        date(2026, 12, 6): "Itsenäisyyspäivä",
        date(2026, 12, 24): "Jouluaatto",
        date(2026, 12, 25): "Joulupäivä",
        date(2026, 12, 26): "Tapaninpäivä",
    },
    2027: {
        date(2027, 1, 1): "Uudenvuodenpäivä",
        date(2027, 1, 6): "Loppiainen",
        date(2027, 3, 26): "Pitkäperjantai",
        date(2027, 3, 28): "Pääsiäispäivä",
        date(2027, 3, 29): "Toinen pääsiäispäivä",
        date(2027, 5, 1): "Vappu",
        date(2027, 5, 6): "Helatorstai",
        date(2027, 5, 16): "Helluntaipäivä",
        date(2027, 6, 25): "Juhannusaatto",
        date(2027, 6, 26): "Juhannuspäivä",
        date(2027, 11, 6): "Pyhäinpäivä",
        date(2027, 12, 6): "Itsenäisyyspäivä",
        date(2027, 12, 24): "Jouluaatto",
        date(2027, 12, 25): "Joulupäivä",
        date(2027, 12, 26): "Tapaninpäivä",
    },
    2028: {
        date(2028, 1, 1): "Uudenvuodenpäivä",
        date(2028, 1, 6): "Loppiainen",
        date(2028, 4, 14): "Pitkäperjantai",
        date(2028, 4, 16): "Pääsiäispäivä",
        date(2028, 4, 17): "Toinen pääsiäispäivä",
        date(2028, 5, 1): "Vappu",
        date(2028, 5, 25): "Helatorstai",
        date(2028, 6, 4): "Helluntaipäivä",
        date(2028, 6, 23): "Juhannusaatto",
        date(2028, 6, 24): "Juhannuspäivä",
        date(2028, 11, 4): "Pyhäinpäivä",
        date(2028, 12, 6): "Itsenäisyyspäivä",
        date(2028, 12, 24): "Jouluaatto",
        date(2028, 12, 25): "Joulupäivä",
        date(2028, 12, 26): "Tapaninpäivä",
    },
    2029: {
        date(2029, 1, 1): "Uudenvuodenpäivä",
        date(2029, 1, 6): "Loppiainen",
        date(2029, 3, 30): "Pitkäperjantai",
        date(2029, 4, 1): "Pääsiäispäivä",
        date(2029, 4, 2): "Toinen pääsiäispäivä",
        date(2029, 5, 1): "Vappu",
        date(2029, 5, 10): "Helatorstai",
        date(2029, 5, 20): "Helluntaipäivä",
        date(2029, 6, 22): "Juhannusaatto",
        date(2029, 6, 23): "Juhannuspäivä",
        date(2029, 11, 3): "Pyhäinpäivä",
        date(2029, 12, 6): "Itsenäisyyspäivä",
        date(2029, 12, 24): "Jouluaatto",
        date(2029, 12, 25): "Joulupäivä",
        date(2029, 12, 26): "Tapaninpäivä",
    },
    2030: {
        date(2030, 1, 1): "Uudenvuodenpäivä",
        date(2030, 1, 6): "Loppiainen",
        date(2030, 4, 19): "Pitkäperjantai",
        date(2030, 4, 21): "Pääsiäispäivä",
        date(2030, 4, 22): "Toinen pääsiäispäivä",
        date(2030, 5, 1): "Vappu",
        date(2030, 5, 30): "Helatorstai",
        date(2030, 6, 9): "Helluntaipäivä",
        date(2030, 6, 21): "Juhannusaatto",
        date(2030, 6, 22): "Juhannuspäivä",
        date(2030, 11, 2): "Pyhäinpäivä",
        date(2030, 12, 6): "Itsenäisyyspäivä",
        date(2030, 12, 24): "Jouluaatto",
        date(2030, 12, 25): "Joulupäivä",
        date(2030, 12, 26): "Tapaninpäivä",
    },
}

# The named days of 150/1930 § 5, as the package names them: the church holidays (pyhäpäivät
# besides Sundays, kirkkolaki), Independence Day, May Day, Midsummer Eve and Christmas Eve.
# Saturdays and Sundays come on top of these.
SECTION_5_NAMES = {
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

ALL_YEARS = range(FIRST_YEAR, LAST_YEAR + 1)
# The last day a roll can start from without leaving the supported years (2100-12-31 is a
# Friday, so every day up to it rolls within 2100).
DAYS = st.dates(min_value=date(FIRST_YEAR, 1, 1), max_value=date(LAST_YEAR, 12, 31))


@pytest.mark.parametrize("year", PUBLISHED)
def test_holiday_dates_match_the_published_list(year: int) -> None:
    assert finnish_holidays(year) == PUBLISHED[year]


@pytest.mark.parametrize("year", ALL_YEARS)
def test_the_package_returns_exactly_the_section_5_days_every_year(year: int) -> None:
    days = finnish_holidays(year)
    names = [name for day in days for name in holiday_names(day)]

    assert sorted(names) == sorted(SECTION_5_NAMES)


def test_two_holidays_on_one_day() -> None:
    # Ascension Day on May Day, a Thursday (the only such day in 1992-2100).
    assert finnish_holidays(2008)[date(2008, 5, 1)] == "Helatorstai; Vappu"
    assert holiday_names(date(2008, 5, 1)) == {"Helatorstai", "Vappu"}
    assert next_business_day(date(2008, 5, 1)) == date(2008, 5, 2)
    assert holiday_names(date(2008, 5, 2)) == frozenset()


def test_the_engine_list_is_the_section_5_list() -> None:
    assert DEADLINE_HOLIDAY_NAMES == SECTION_5_NAMES


def test_the_supported_years() -> None:
    # 1992: Ascension Day was on the Saturday before until 1991 (Almanac Office, University of
    # Helsinki); the package has it on the Thursday in 1991 (owner, 2026-10-16).
    assert (FIRST_YEAR, LAST_YEAR) == (1992, 2100)


@pytest.mark.parametrize("year", [1900, FIRST_YEAR - 1, LAST_YEAR + 1, 2200])
def test_a_year_outside_the_supported_range_is_refused(year: int) -> None:
    with pytest.raises(ValueError, match="1992-2100"):
        finnish_holidays(year)
    with pytest.raises(ValueError, match="1992-2100"):
        is_deadline_holiday(date(year, 6, 1))


def test_the_holidays_are_read_only() -> None:
    holidays = finnish_holidays(2026)

    with pytest.raises(TypeError):
        holidays[date(2026, 3, 3)] = "Ei pyhä"  # type: ignore[index]
    assert date(2026, 3, 3) not in finnish_holidays(2026)


@pytest.mark.parametrize("day", sorted(PUBLISHED[2026]), ids=lambda d: PUBLISHED[2026][d])
def test_every_holiday_and_eve_is_a_deadline_holiday(day: date) -> None:
    assert is_deadline_holiday(day)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 3, 7), True),  # Saturday (arkilauantai)
        (date(2026, 3, 8), True),  # Sunday
        (date(2026, 3, 9), False),  # Monday
        (date(2026, 4, 4), True),  # Easter Saturday: a Saturday, not a named day
        (date(2026, 4, 30), False),  # May Day Eve isn't on the list
        (date(2026, 12, 31), False),  # New Year's Eve isn't on the list
        (date(2026, 2, 5), False),  # Runeberg's day: a flag day, not a holiday
    ],
)
def test_weekdays_and_other_days(day: date, expected: bool) -> None:
    assert is_deadline_holiday(day) is expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        # A business day stays.
        (date(2026, 3, 10), date(2026, 3, 10)),
        # A Saturday and a Sunday roll to Monday.
        (date(2026, 3, 7), date(2026, 3, 9)),
        (date(2026, 3, 8), date(2026, 3, 9)),
        # Each named day of 2026.
        (date(2026, 1, 1), date(2026, 1, 2)),  # Thu → Fri
        (date(2026, 1, 6), date(2026, 1, 7)),  # Tue → Wed
        (date(2026, 4, 3), date(2026, 4, 7)),  # Good Friday → Sat, Easter, Easter Monday → Tue
        (date(2026, 4, 5), date(2026, 4, 7)),
        (date(2026, 4, 6), date(2026, 4, 7)),
        (date(2026, 5, 1), date(2026, 5, 4)),  # May Day Fri → Mon
        (date(2026, 5, 14), date(2026, 5, 15)),  # Ascension Thu → Fri
        (date(2026, 5, 24), date(2026, 5, 25)),  # Whit Sunday → Mon
        (date(2026, 6, 19), date(2026, 6, 22)),  # Midsummer Eve Fri → Midsummer Day → Mon
        (date(2026, 6, 20), date(2026, 6, 22)),
        (date(2026, 10, 31), date(2026, 11, 2)),  # All Saints' Day Sat → Mon
        (date(2026, 12, 6), date(2026, 12, 7)),  # Independence Day Sun → Mon
        # A holiday followed by a weekend: Christmas Eve Thu, Christmas Fri, St Stephen's Sat, Sun.
        (date(2026, 12, 24), date(2026, 12, 28)),
        (date(2026, 12, 25), date(2026, 12, 28)),
        (date(2026, 12, 26), date(2026, 12, 28)),
        # Across the year boundary: New Year's Day 2028 is a Saturday.
        (date(2027, 12, 31), date(2027, 12, 31)),  # a Friday stays
        (date(2028, 1, 1), date(2028, 1, 3)),
        (date(2027, 12, 24), date(2027, 12, 27)),  # Christmas Eve Fri, Christmas Sat, Sun
        # Rolling into the next year: Saturday 31 December 2022, New Year's Day on Sunday.
        (date(2022, 12, 31), date(2023, 1, 2)),
        # New Year's Day 2027 is a Friday: Fri, Sat, Sun → Mon 4 January.
        (date(2027, 1, 1), date(2027, 1, 4)),
        # Epiphany on a Saturday (2029) rolls past the Sunday.
        (date(2029, 1, 6), date(2029, 1, 8)),
        # Christmas Eve on a Monday (2029): Mon, Tue, Wed → Thu.
        (date(2029, 12, 24), date(2029, 12, 27)),
    ],
)
def test_next_business_day(day: date, expected: date) -> None:
    assert next_business_day(day) == expected


@pytest.mark.parametrize(
    ("day", "days", "expected"),
    [
        (date(2026, 10, 16), 0, date(2026, 10, 16)),
        (date(2026, 10, 16), 1, date(2026, 10, 17)),  # the start day isn't counted
        (date(2026, 10, 16), 30, date(2026, 11, 15)),
        (date(2026, 12, 20), 14, date(2027, 1, 3)),  # across the year boundary
        (date(2028, 2, 28), 1, date(2028, 2, 29)),  # leap day
        (date(2026, 12, 24), 7, date(2026, 12, 31)),  # holidays count as days; only the last rolls
    ],
)
def test_add_days(day: date, days: int, expected: date) -> None:
    assert add_days(day, days) == expected


def test_add_days_refuses_a_negative_count() -> None:
    with pytest.raises(ValueError, match="negative"):
        add_days(date(2026, 10, 16), -1)


def test_a_period_across_christmas_and_new_year() -> None:
    # 14 days from Sunday 20 December 2026 end on Sunday 3 January 2027 → Monday 4 January.
    assert next_business_day(add_days(date(2026, 12, 20), 14)) == date(2027, 1, 4)


def test_a_period_ending_on_a_holiday_rolls() -> None:
    # Served Wednesday 2 December 2026, 4 days: the 6th is Independence Day (Sunday) → Monday 7th.
    assert next_business_day(add_days(date(2026, 12, 2), 4)) == date(2026, 12, 7)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 10, 16), 0, date(2026, 10, 16)),
        (date(2026, 10, 16), 1, date(2026, 11, 16)),  # the same day of the next month
        (date(2026, 12, 15), 1, date(2027, 1, 15)),  # across the year boundary
        (date(2027, 1, 31), 1, date(2027, 2, 28)),  # no 31st: the month's last day
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # leap year
        (date(2026, 8, 31), 1, date(2026, 9, 30)),
        (date(2026, 1, 30), 1, date(2026, 2, 28)),
        (date(2026, 2, 28), 1, date(2026, 3, 28)),  # a month end start isn't kept at the end
        (date(2027, 11, 30), 3, date(2028, 2, 29)),
        (date(2026, 12, 24), 1, date(2027, 1, 24)),  # holidays count; only the last day rolls
    ],
)
def test_add_months(day: date, months: int, expected: date) -> None:
    assert add_months(day, months) == expected


def test_add_months_refuses_a_negative_count() -> None:
    with pytest.raises(ValueError, match="negative"):
        add_months(date(2026, 10, 16), -1)


def test_a_month_ending_on_a_weekend_rolls() -> None:
    # 31 January 2027 + 1 month: Sunday 28 February → Monday 1 March.
    assert next_business_day(add_months(date(2027, 1, 31), 1)) == date(2027, 3, 1)


@given(DAYS, st.integers(min_value=0, max_value=120))
def test_add_months_keeps_the_day_or_ends_the_month(day: date, months: int) -> None:
    result = add_months(day, months)
    assert (result.year - day.year) * 12 + result.month - day.month == months
    next_day = result + timedelta(days=1)
    assert result.day == day.day or (result.day < day.day and next_day.day == 1)


@given(DAYS)
def test_next_business_day_is_never_a_deadline_holiday(day: date) -> None:
    assert not is_deadline_holiday(next_business_day(day))


@given(DAYS)
def test_next_business_day_is_never_earlier(day: date) -> None:
    assert next_business_day(day) >= day


@given(DAYS)
def test_next_business_day_is_the_first_one(day: date) -> None:
    result = next_business_day(day)
    skipped = [day + timedelta(days=n) for n in range((result - day).days)]
    assert all(is_deadline_holiday(d) for d in skipped)


@given(DAYS, st.integers(min_value=0, max_value=3650))
def test_add_days_moves_by_exactly_the_count(day: date, days: int) -> None:
    assert (add_days(day, days) - day).days == days


@pytest.mark.parametrize("source", [COUNTING_RULE, DEADLINE_HOLIDAYS], ids=lambda s: s.section)
def test_the_rules_cite_150_1930_on_finlex(source: LegalSource) -> None:
    assert source.statute_id == "150/1930"
    assert source.url == "https://www.finlex.fi/fi/laki/ajantasa/1930/19300150"
    assert source.checked_on == date(2026, 10, 16)


def test_the_sources_quote_the_sections() -> None:
    assert COUNTING_RULE.section == "2 §"
    assert "ei lueta määräaikaan" in COUNTING_RULE.text
    assert DEADLINE_HOLIDAYS.section == "5 §"
    assert "joulu- tai juhannusaatto tahi arkilauantai" in DEADLINE_HOLIDAYS.text


def test_the_month_rule_cites_1182_71() -> None:
    assert EU_MONTH_PERIOD.statute_id == "1182/71"
    assert EU_MONTH_PERIOD.section == "3 artikla 2 kohta c alakohta"
    assert "tuon kuukauden viimeisen päivän" in EU_MONTH_PERIOD.text
