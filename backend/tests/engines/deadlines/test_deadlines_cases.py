"""The table-driven appeal deadline cases in `cases/*.yaml` (ADR-0018, task 4.3).

Each case is a decision's fields, an optional `today` and the expected result with a one-line
derivation. The decision is in force when it has an authority, a benefit and a decision date,
otherwise proposed. `today` defaults to the decision date (or the sending date), so a case is
due unless it says otherwise. Dates are TEST values.

Besides each case, the set as a whole must cover every delivery rule and table row, every
assumption, Saturdays, Sundays, each of the 15 named days of 150/1930 § 5, a service day that
isn't rolled, the year end and every reason for no deadline: checked from the results, so a
case edited away from its purpose fails here rather than silently.
"""

from datetime import date
from pathlib import Path
from typing import Annotated

import pytest
import yaml
from deadline_support import appeal, decision
from pydantic import BaseModel, ConfigDict, Field

from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    DeadlineAssumption,
    DeadlineKind,
    DeliveryMethod,
)
from raindeer.engines.deadlines.appeal import (
    AppealDeadline,
    NoDeadline,
    NoDeadlineReason,
    appeal_deadline,
)
from raindeer.engines.deadlines.calendar import (
    DEADLINE_HOLIDAY_NAMES,
    holiday_names,
    is_deadline_holiday,
)
from raindeer.engines.deadlines.rules import (
    APPEAL_WINDOWS,
    DELIVERY_RULES,
    LETTER_PERIOD_RULE_ID,
)

CASES_DIR = Path(__file__).parent / "cases"
MINIMUM_CASES = 40
_SATURDAY, _SUNDAY = 5, 6


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CaseAppeal(_Strict):
    type: AppealType
    period_days: int


class CaseDecision(_Strict):
    authority: Authority | None = None
    benefit: BenefitCode | None = None
    decision_date: date | None = None
    sent_date: date | None = None
    delivery_method: DeliveryMethod | None = None
    appeal: CaseAppeal | None = None


class ExpectedDeadline(_Strict):
    due_date: date
    served_on: date
    kind: DeadlineKind
    rule_id: str
    delivery_rule_id: str
    assumptions: tuple[DeadlineAssumption, ...]


class ExpectedNoDeadline(_Strict):
    no_deadline: NoDeadlineReason
    due_date: date | None = None


class Case(_Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
    derivation: Annotated[str, Field(min_length=10)]
    decision: CaseDecision
    today: date | None = None
    expected: ExpectedDeadline | ExpectedNoDeadline

    def run(self) -> AppealDeadline | NoDeadline:
        fields = self.decision
        letter = fields.appeal
        subject = decision(
            authority=fields.authority,
            benefit=fields.benefit,
            decision_date=fields.decision_date,
            sent_date=fields.sent_date,
            delivery_method=fields.delivery_method,
            appeal=None if letter is None else appeal(letter.type, letter.period_days),
        )
        today = self.today or fields.decision_date or fields.sent_date
        assert today is not None, f"{self.id}: give `today` for a decision without dates"
        return appeal_deadline(subject, today)


def _load() -> list[tuple[str, Case]]:
    loaded: list[tuple[str, Case]] = []
    for path in sorted(CASES_DIR.glob("*.yaml")):
        for raw in yaml.safe_load(path.read_text(encoding="utf-8")):
            case = Case.model_validate(raw)
            loaded.append((f"{path.stem}/{case.id}", case))
    return loaded


CASES = _load()


def _results() -> list[tuple[Case, AppealDeadline | NoDeadline]]:
    return [(case, case.run()) for _, case in CASES]


@pytest.mark.parametrize(("name", "case"), CASES, ids=[name for name, _ in CASES])
def test_case(name: str, case: Case) -> None:
    result = case.run()
    expected = case.expected
    if isinstance(expected, ExpectedNoDeadline):
        assert result == NoDeadline(reason=expected.no_deadline, due_date=expected.due_date)
        return
    assert isinstance(result, AppealDeadline), f"{name}: {result!r}"
    assert (
        result.due_date,
        result.served_on,
        result.kind,
        result.rule_id,
        result.delivery_rule_id,
        result.assumptions,
    ) == (
        expected.due_date,
        expected.served_on,
        expected.kind,
        expected.rule_id,
        expected.delivery_rule_id,
        expected.assumptions,
    )


def test_there_are_enough_cases_and_their_ids_are_unique() -> None:
    assert len(CASES) >= MINIMUM_CASES
    ids = [case.id for _, case in CASES]
    assert len(ids) == len(set(ids))


def test_the_cases_cover_every_rule_and_assumption() -> None:
    deadlines = [r for _, r in _results() if isinstance(r, AppealDeadline)]
    assert {r.delivery_rule_id for r in deadlines} == {rule.id for rule in DELIVERY_RULES}
    assert {r.rule_id for r in deadlines} == {
        *(window.id for window in APPEAL_WINDOWS),
        LETTER_PERIOD_RULE_ID,
    }
    assert {a for r in deadlines for a in r.assumptions} == set(DeadlineAssumption)
    assert {r.kind for r in deadlines} == {
        DeadlineKind.RECONSIDERATION_REQUEST,
        DeadlineKind.APPEAL,
    }
    # Exact dates too, not only estimates.
    assert any(not r.assumptions for r in deadlines)


def test_the_cases_cover_weekends_every_named_day_and_the_year_end() -> None:
    deadlines = [r for _, r in _results() if isinstance(r, AppealDeadline)]
    last_days = [r.last_day for r in deadlines]
    named = {name for day in last_days for name in holiday_names(day)} & DEADLINE_HOLIDAY_NAMES
    assert named == DEADLINE_HOLIDAY_NAMES
    plain_weekends = {day.weekday() for day in last_days if not holiday_names(day)}
    assert {_SATURDAY, _SUNDAY} <= plain_weekends
    # A service day on a deadline holiday stays where it is; only the last day rolls.
    assert any(is_deadline_holiday(r.served_on) for r in deadlines)
    # Periods running into the next year, and a roll from one year into the next.
    assert any(r.sent_on.year < r.last_day.year for r in deadlines)
    assert any(r.last_day.year < r.due_date.year for r in deadlines)


def test_the_cases_cover_every_reason_for_no_deadline() -> None:
    reasons = {r.reason for _, r in _results() if isinstance(r, NoDeadline)}
    assert reasons == set(NoDeadlineReason)


def test_every_case_file_is_a_list_of_cases() -> None:
    for path in sorted(CASES_DIR.glob("*.yaml")):
        assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8")), list), path.name
