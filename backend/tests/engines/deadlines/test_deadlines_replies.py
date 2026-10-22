"""Reply dates for submitted drafts (ADR-0018, task 4.11): a data request gets one month (GDPR
art. 12(3)), counted as Regulation 1182/71 art. 3 counts months and rolled past a day a deadline
can't end on; other draft types get none."""

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from raindeer.domain.drafts import DraftType
from raindeer.engines.deadlines.calendar import FIRST_YEAR, add_months, is_deadline_holiday
from raindeer.engines.deadlines.replies import reply_due
from raindeer.engines.deadlines.rules import REPLY_RULES, reply_rule
from raindeer.engines.deadlines.sources import (
    EU_LAST_DAY,
    EU_MONTH_PERIOD,
    EU_PUBLIC_HOLIDAYS,
    GDPR_REPLY_PERIOD,
)

# A month after the submitting day, then rolled (150/1930 § 5 days, `calendar.py`).
CASES = [
    # 31 January → the end of February: Friday 28 February 2025.
    (date(2025, 1, 31), date(2025, 2, 28)),
    # Leap year: Tuesday 29 February 2028.
    (date(2028, 1, 31), date(2028, 2, 29)),
    # Sunday 28 February 2027 → Monday 1 March.
    (date(2027, 1, 31), date(2027, 3, 1)),
    # Saturday 28 February 2026 → Monday 2 March.
    (date(2026, 1, 31), date(2026, 3, 2)),
    # 15 December → Friday 15 January 2027, across the year boundary.
    (date(2026, 12, 15), date(2027, 1, 15)),
    # Saturday 14 November 2026 → Monday 16 November.
    (date(2026, 10, 14), date(2026, 11, 16)),
    # Christmas Eve (Thursday) 2026, then Christmas Day, Boxing Day, Sunday → Monday 28 December.
    (date(2026, 11, 24), date(2026, 12, 28)),
    # Independence Day, Monday 6 December 2027 → Tuesday 7 December.
    (date(2027, 11, 6), date(2027, 12, 7)),
    # Midsummer Eve, Friday 19 June 2026 → Monday 22 June (Midsummer Day, then Sunday).
    (date(2026, 5, 19), date(2026, 6, 22)),
    # Submitted on a Saturday: counting starts anyway; Tuesday 17 November 2026.
    (date(2026, 10, 17), date(2026, 11, 17)),
]
NO_RULE = [t for t in DraftType if t is not DraftType.DATA_REQUEST]
# The latest submitting day whose reply date still falls in the supported years.
SUBMITTED = st.dates(min_value=date(FIRST_YEAR, 1, 1), max_value=date(2100, 11, 30))


@pytest.mark.parametrize(("submitted_on", "expected"), CASES, ids=str)
def test_a_data_request_is_answered_within_a_month(submitted_on: date, expected: date) -> None:
    assert reply_due(DraftType.DATA_REQUEST, submitted_on) == expected


@pytest.mark.parametrize("draft_type", NO_RULE, ids=str)
def test_other_draft_types_have_no_reply_date(draft_type: DraftType) -> None:
    assert reply_rule(draft_type) is None
    assert reply_due(draft_type, date(2026, 10, 16)) is None


def test_the_reply_rules_are_exactly_the_sourced_rows() -> None:
    assert {(r.draft_type, r.id, r.months) for r in REPLY_RULES} == {
        (DraftType.DATA_REQUEST, "reply.data_request", 1)
    }
    rule = reply_rule(DraftType.DATA_REQUEST)
    assert rule is not None
    assert rule.sources == (GDPR_REPLY_PERIOD, EU_MONTH_PERIOD, EU_LAST_DAY, EU_PUBLIC_HOLIDAYS)


def test_the_sources_quote_the_articles() -> None:
    assert (GDPR_REPLY_PERIOD.statute_id, GDPR_REPLY_PERIOD.section) == (
        "2016/679",
        "12 artikla 3 kohta",
    )
    assert "kuukauden kuluessa pyynnön vastaanottamisesta" in GDPR_REPLY_PERIOD.text
    assert (EU_LAST_DAY.statute_id, EU_LAST_DAY.section) == ("1182/71", "3 artikla 4 kohta")
    assert "seuraavan työpäivän viimeisen tunnin" in EU_LAST_DAY.text
    assert (EU_PUBLIC_HOLIDAYS.statute_id, EU_PUBLIC_HOLIDAYS.section) == (
        "1182/71",
        "2 artikla 1 kohta",
    )
    assert "siinä jäsenvaltiossa" in EU_PUBLIC_HOLIDAYS.text


@given(SUBMITTED)
def test_a_reply_date_is_never_a_deadline_holiday(submitted_on: date) -> None:
    due = reply_due(DraftType.DATA_REQUEST, submitted_on)
    assert due is not None
    assert not is_deadline_holiday(due)


@given(SUBMITTED)
def test_a_reply_date_is_the_month_end_or_the_first_business_day_after(
    submitted_on: date,
) -> None:
    due = reply_due(DraftType.DATA_REQUEST, submitted_on)
    end = add_months(submitted_on, 1)
    assert due is not None
    assert due >= end
    assert all(is_deadline_holiday(end + timedelta(days=n)) for n in range((due - end).days))


@given(SUBMITTED, SUBMITTED)
def test_a_later_submission_never_gives_an_earlier_reply_date(a: date, b: date) -> None:
    first, second = sorted((a, b))
    assert reply_due(DraftType.DATA_REQUEST, first) <= reply_due(  # type: ignore[operator]
        DraftType.DATA_REQUEST, second
    )
