"""The study grant's voluntary return date in the deadline table (ADR-0034, 5; phase 12, D12):
30 April of the year after the aid year, as Kela states it, not rolled to a business day, with
Kela's page as its source."""

from datetime import date

import pytest

from raindeer.commands.corpus.seed_parameters import REFERENCE_DIR, read_snapshot
from raindeer.domain.kinds import DeadlineKind
from raindeer.engines.deadlines import rules, sources
from raindeer.engines.deadlines.calendar import is_deadline_holiday
from raindeer.engines.rules import study_aid
from raindeer.queries.provenance import rule_sources


def test_the_table_version_is_the_day_the_study_aid_rule_was_added() -> None:
    assert rules.TABLE_VERSION == "2026-11-21"


def test_the_return_rule_is_a_fixed_date_of_kind_other_with_kelas_page() -> None:
    rule = rules.STUDY_AID_RETURN
    assert rule.id == "study_aid.voluntary_return"
    assert rule.kind is DeadlineKind.OTHER
    assert (rule.month, rule.day, rule.years_after) == (4, 30, 1)
    assert rule.sources == (sources.KELA_STUDY_AID_RETURN,)
    assert len(rules.FIXED_DATE_RULES) == 1 and rules.FIXED_DATE_RULES[0] is rule


@pytest.mark.parametrize(
    ("year", "due"),
    [(2025, date(2026, 4, 30)), (2026, date(2027, 4, 30)), (2027, date(2028, 4, 30))],
)
def test_the_due_date_is_30_april_of_the_following_year(year: int, due: date) -> None:
    assert rules.fixed_due_date(rules.STUDY_AID_RETURN, year) == due


def test_the_date_is_not_rolled_to_a_business_day() -> None:
    # 30.4.2028 is a Sunday and 1.5. a holiday: Kela's date still stands.
    due = rules.fixed_due_date(rules.STUDY_AID_RETURN, 2027)
    assert due.weekday() == 6 and is_deadline_holiday(due)
    assert due == date(2028, 4, 30)


def test_the_source_quote_is_in_kelas_snapshot_and_names_the_date() -> None:
    source = sources.KELA_STUDY_AID_RETURN
    assert source.anchor is None
    assert source.url == study_aid.KELA_RETURN_PAGE.url
    assert source.checked_on == study_aid.KELA_RETURN_PAGE.read_on
    lines = read_snapshot(REFERENCE_DIR, study_aid.KELA_RETURN_PAGE.snapshot)
    assert any(source.text in line for line in lines)
    assert "huhtikuun 30. päivä" in source.text
    # The page has no headings: the section names what the snapshot shows, the page's version.
    assert source.section in " ".join(lines)


def test_the_provenance_sheet_lists_kelas_page_and_no_counting_rule() -> None:
    # Not counted or rolled by 150/1930: its date is Kela's own.
    assert rule_sources(rules.STUDY_AID_RETURN.id, None) == (sources.KELA_STUDY_AID_RETURN,)
