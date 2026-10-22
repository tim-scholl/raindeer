"""`appeal_deadline` (ADR-0018 steps 1-5): what it returns beyond the table-driven cases in
`cases/*.yaml`, and the properties that hold for any decision. Dates are TEST values."""

from datetime import date, timedelta

import pytest
from deadline_support import appeal, decision
from hypothesis import given
from hypothesis import strategies as st

from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    DeadlineAssumption,
    DeadlineKind,
    DeliveryMethod,
)
from raindeer.domain.models import AppealInstructions
from raindeer.engines.deadlines.appeal import (
    AppealDeadline,
    NoDeadline,
    NoDeadlineReason,
    appeal_deadline,
)
from raindeer.engines.deadlines.calendar import FIRST_YEAR, LAST_YEAR, is_deadline_holiday
from raindeer.engines.deadlines.rules import TABLE_VERSION

# Early enough that no due date in the generated range is before it.
LONG_AGO = date(FIRST_YEAR, 1, 1)


def _deadline(result: AppealDeadline | NoDeadline) -> AppealDeadline:
    assert isinstance(result, AppealDeadline), result
    return result


def test_rule_inputs_hold_every_input_the_values_used_and_the_table_version() -> None:
    # Aleksi's revised housing allowance, as the golden letter has it.
    result = _deadline(
        appeal_deadline(
            decision(
                benefit=BenefitCode.HOUSING_ALLOWANCE,
                decision_date=date(2026, 9, 15),
                sent_date=date(2026, 9, 16),
                delivery_method=DeliveryMethod.ELECTRONIC,
                appeal=appeal(AppealType.RECONSIDERATION, 30),
            ),
            date(2026, 10, 16),
        )
    )
    assert result.rule_inputs == {
        "table_version": TABLE_VERSION,
        "authority": "kela",
        "benefit": "housing_allowance",
        "decision_date": "2026-09-15",
        "sent_date": "2026-09-16",
        "delivery_method": "electronic",
        "appeal_type": "reconsideration",
        "letter_period_days": 30,
        "sent_on": "2026-09-16",
        "delivery_rule_id": "delivery.kela.electronic",
        "served_on": "2026-09-23",
        "table_period_days": None,
        "period_days": 30,
        "last_day": "2026-10-23",
        "assumptions": ["letter_period_only"],
    }
    assert result.due_date == date(2026, 10, 23)
    assert result.rule_id == "appeal.letter_period"


def test_rule_inputs_keep_a_missing_input_missing() -> None:
    result = _deadline(
        appeal_deadline(decision(decision_date=date(2027, 3, 2), appeal=appeal()), date(2027, 3, 2))
    )
    inputs = result.rule_inputs
    assert (inputs["sent_date"], inputs["delivery_method"]) == (None, None)
    assert (inputs["sent_on"], inputs["delivery_rule_id"]) == ("2027-03-02", "delivery.in_person")
    assert inputs["table_period_days"] == 30
    # The assumptions go with the inputs, so a stored deadline says it is an estimate.
    assert inputs["assumptions"] == ["sent_date_from_decision_date", "shortest_delivery"]
    assert inputs["assumptions"] == [a.value for a in result.assumptions]


@pytest.mark.parametrize(
    ("appeal_type", "kind"),
    [
        (AppealType.RECONSIDERATION, DeadlineKind.RECONSIDERATION_REQUEST),
        (AppealType.APPEAL, DeadlineKind.APPEAL),
    ],
)
def test_the_kind_follows_the_appeal_type(appeal_type: AppealType, kind: DeadlineKind) -> None:
    result = appeal_deadline(
        decision(decision_date=date(2026, 11, 2), appeal=appeal(appeal_type)), date(2026, 11, 2)
    )
    assert _deadline(result).kind is kind


def test_the_letter_period_is_the_period_whatever_the_table_when_they_agree() -> None:
    result = _deadline(
        appeal_deadline(
            decision(
                decision_date=date(2026, 11, 2),
                sent_date=date(2026, 11, 2),
                delivery_method=DeliveryMethod.POST,
                appeal=appeal(period_days=30),
            ),
            date(2026, 11, 2),
        )
    )
    assert result.assumptions == ()
    assert result.period_days == 30


def test_a_sending_date_before_the_decision_date_is_taken_as_given() -> None:
    # Inconsistent, but the earlier date can only make the deadline earlier.
    result = _deadline(
        appeal_deadline(
            decision(
                decision_date=date(2026, 11, 9),
                sent_date=date(2026, 11, 2),
                delivery_method=DeliveryMethod.POST,
                appeal=appeal(),
            ),
            date(2026, 11, 2),
        )
    )
    assert (result.sent_on, result.due_date) == (date(2026, 11, 2), date(2026, 12, 9))
    assert result.assumptions == ()


def test_no_deadline_carries_a_date_only_when_past_due() -> None:
    subject = decision(decision_date=date(2026, 11, 2), appeal=None)
    assert appeal_deadline(subject, date(2026, 11, 2)) == NoDeadline(
        reason=NoDeadlineReason.NO_APPEAL_INSTRUCTIONS
    )


# Properties. Dates stay inside the calendar's years with room for a period of up to 120 days.
_days = st.dates(min_value=date(FIRST_YEAR, 1, 1), max_value=date(LAST_YEAR - 1, 6, 30))
_methods = st.one_of(st.none(), st.sampled_from(DeliveryMethod))
_authorities = st.one_of(st.none(), st.sampled_from(Authority))
_benefits = st.one_of(st.none(), st.sampled_from(BenefitCode))
_letters = st.builds(appeal, st.sampled_from(AppealType), st.integers(min_value=1, max_value=120))


@given(
    sent=_days,
    later_by=st.integers(min_value=0, max_value=60),
    method=_methods,
    authority=_authorities,
    benefit=_benefits,
    letter=_letters,
)
def test_a_later_sending_date_never_gives_an_earlier_due_date(
    sent: date,
    later_by: int,
    method: DeliveryMethod | None,
    authority: Authority | None,
    benefit: BenefitCode | None,
    letter: AppealInstructions,
) -> None:
    def due(sent_date: date) -> date:
        subject = decision(
            authority=authority,
            benefit=benefit,
            decision_date=sent,
            sent_date=sent_date,
            delivery_method=method,
            appeal=letter,
        )
        return _deadline(appeal_deadline(subject, LONG_AGO)).due_date

    assert due(sent) <= due(sent + timedelta(days=later_by))


@given(
    decided=_days,
    sent_after=st.integers(min_value=0, max_value=60),
    method=st.sampled_from(DeliveryMethod),
    drop_sent_date=st.booleans(),
    drop_method=st.booleans(),
    authority=_authorities,
    benefit=_benefits,
    letter=_letters,
)
def test_an_estimate_is_never_later_than_with_the_missing_input_filled_in(
    decided: date,
    sent_after: int,
    method: DeliveryMethod,
    drop_sent_date: bool,
    drop_method: bool,
    authority: Authority | None,
    benefit: BenefitCode | None,
    letter: AppealInstructions,
) -> None:
    # A letter is sent on or after the day it was decided.
    sent = decided + timedelta(days=sent_after)

    def run(sent_date: date | None, delivery_method: DeliveryMethod | None) -> AppealDeadline:
        subject = decision(
            authority=authority,
            benefit=benefit,
            decision_date=decided,
            sent_date=sent_date,
            delivery_method=delivery_method,
            appeal=letter,
        )
        return _deadline(appeal_deadline(subject, LONG_AGO))

    estimate = run(None if drop_sent_date else sent, None if drop_method else method)
    actual = run(sent, method)
    assert estimate.due_date <= actual.due_date
    assert (DeadlineAssumption.SENT_DATE_FROM_DECISION_DATE in estimate.assumptions) is (
        drop_sent_date
    )
    assert (DeadlineAssumption.SHORTEST_DELIVERY in estimate.assumptions) is drop_method


@given(
    sent=_days,
    method=_methods,
    authority=_authorities,
    benefit=_benefits,
    letter=_letters,
)
def test_a_due_date_is_never_a_deadline_holiday_and_ends_the_period_or_later(
    sent: date,
    method: DeliveryMethod | None,
    authority: Authority | None,
    benefit: BenefitCode | None,
    letter: AppealInstructions,
) -> None:
    subject = decision(
        authority=authority,
        benefit=benefit,
        decision_date=sent,
        sent_date=sent,
        delivery_method=method,
        appeal=letter,
    )
    result = _deadline(appeal_deadline(subject, LONG_AGO))
    assert not is_deadline_holiday(result.due_date)
    assert result.served_on >= result.sent_on
    assert result.last_day == result.served_on + timedelta(days=result.period_days)
    assert result.last_day <= result.due_date < result.last_day + timedelta(days=7)
    assert result.period_days <= letter.period_days


# Any date and any number of days the domain allows, up to `date.max`.
_any_letters = st.builds(
    appeal, st.sampled_from(AppealType), st.integers(min_value=1, max_value=10**7)
)


@given(
    decided=st.dates(),
    today=st.dates(),
    method=_methods,
    authority=_authorities,
    benefit=_benefits,
    letter=st.one_of(st.none(), _any_letters),
)
def test_any_decision_gives_a_result_not_an_error(
    decided: date,
    today: date,
    method: DeliveryMethod | None,
    authority: Authority | None,
    benefit: BenefitCode | None,
    letter: AppealInstructions | None,
) -> None:
    subject = decision(
        authority=authority,
        benefit=benefit,
        decision_date=decided,
        sent_date=decided,
        delivery_method=method,
        appeal=letter,
    )
    result = appeal_deadline(subject, today)
    if isinstance(result, AppealDeadline):
        assert result.due_date >= today
        assert FIRST_YEAR <= result.due_date.year <= LAST_YEAR
    elif result.reason is NoDeadlineReason.PAST_DUE:
        assert result.due_date is not None and result.due_date < today
    else:
        assert result.due_date is None


@pytest.mark.parametrize(
    ("decided", "period_days"),
    [(date(9999, 12, 28), 30), (date(2026, 11, 2), 10**7), (date(1, 1, 1), 30)],
)
def test_dates_beyond_the_calendar_give_no_deadline(decided: date, period_days: int) -> None:
    # No table row, so the letter's days aren't capped.
    subject = decision(
        benefit=BenefitCode.OTHER,
        decision_date=decided,
        sent_date=decided,
        delivery_method=DeliveryMethod.POST,
        appeal=appeal(period_days=period_days),
    )
    assert appeal_deadline(subject, date(1, 1, 1)) == NoDeadline(
        reason=NoDeadlineReason.OUTSIDE_CALENDAR
    )
