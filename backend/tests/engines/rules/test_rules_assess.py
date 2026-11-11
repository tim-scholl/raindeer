"""Benefit assessment (task 6.6; ADR-0028 "Benefit status" and "Reproduction check", D13, D14):
per benefit the status, amount with provenance, period, basis and trace for the month, and the
reproduction of each active housing allowance and yleistuki decision on its own basis.

TEST values: Tampere (group 2, one person's cap 447 EUR), one adult, rent 600 EUR, no utilities,
so the accepted costs are 447 EUR and the full-support income 761 EUR (667 + 94):
- wages 1 000: housing allowance 0,7 x (447 - 0,5 x (1 000 - 761)) = 229,25; yleistuki
  37,21 - 500 / 21,5 = 13,95 a day, x 21,5 = 299,93; toimeentulotuki 578,43 + 600 - (1 000 +
  229,25) < 0;
- wages 400: housing allowance 0,7 x 447 = 312,90 (no deductible); yleistuki 37,21 - 200 / 21,5
  = 27,91 a day, x 21,5 = 600,07; toimeentulotuki 1 178,43 - (400 + 312,90) = 465,53;
- wages 1 640: housing allowance 0,7 x (447 - 439,50) = 5,25, under the 15 EUR minimum: 0.
"""

from datetime import date

import pytest
from case_support import (
    case,
    cents,
    decision,
    fact,
    household,
    ref,
    wages,
)
from rules_support import served_parameters

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.models import Decision, Fact
from raindeer.domain.statuses import BenefitStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.assess import (
    BENEFITS,
    Assessment,
    BenefitAssessment,
    assess,
)
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.trace import ReasonCode, Trace

OCT = date(2026, 10, 1)
SEP = date(2026, 9, 1)
HA = BenefitCode.HOUSING_ALLOWANCE
YT = BenefitCode.YLEISTUKI
TT = BenefitCode.TOIMEENTULOTUKI
OCTOBER = DatePeriod(start=OCT, end=date(2026, 10, 31))


def _assess(file: CaseFile, month: date = OCT) -> Assessment:
    return assess(file, month, served_parameters(), REFERENCE_TABLES)


def _benefit(file: CaseFile, code: BenefitCode, month: date = OCT) -> BenefitAssessment:
    return _assess(file, month).benefit(code)


def _earning(amount: str, *extra: Fact, month: str = "2026-10") -> list[Fact]:
    return [*household(), wages(month, amount), *extra]


def _file(*facts: Fact, decisions: list[Decision] | None = None) -> CaseFile:
    return case(*facts, decisions=decisions or [])


# --- The assessment ----------------------------------------------------------------------------


def test_the_assessment_has_each_benefit_once_with_its_trace() -> None:
    assessment = _assess(_file(*_earning("1000.00")))
    assert assessment.month == OCT and assessment.rules_version == RULES_VERSION
    assert tuple(b.benefit for b in assessment.benefits) == BENEFITS == (YT, HA, TT)
    for item in assessment.benefits:
        assert item.trace.benefit is item.benefit and item.trace.month == OCT
        assert item.trace.reason is None
    assert assessment.benefit(YT).estimate == cents("299.93")
    assert assessment.benefit(HA).estimate == cents("229.25")
    assert assessment.benefit(TT).estimate == Money.zero()


def test_the_month_is_its_first_day() -> None:
    with pytest.raises(ValueError, match="first day"):
        assess(
            _file(*_earning("1000.00")), date(2026, 10, 2), served_parameters(), REFERENCE_TABLES
        )


# --- paid and changed --------------------------------------------------------------------------


def test_a_decision_covering_the_month_with_an_amount_is_paid_at_its_amount() -> None:
    row = decision(HA, "2026-09-01", "2027-04-30", "412.00")
    item = _benefit(_file(*_earning("1000.00"), decisions=[row]), HA)
    assert item.status is BenefitStatus.PAID
    assert item.amount == cents("412.00") and item.provenance is ProvenanceKind.DOCUMENT
    assert item.period == row.period
    assert item.basis[0] == ref(row)
    # The trace is the rules' calculation for the month from the case file.
    assert item.estimate == cents("229.25")


def test_a_corrected_decision_amount_is_the_users() -> None:
    row = decision(HA, "2026-09-01", None, "412.00", corrected=[DecisionField.AMOUNT])
    item = _benefit(_file(*_earning("1000.00"), decisions=[row]), HA)
    assert item.provenance is ProvenanceKind.USER


def test_yleistuki_is_paid_as_the_daily_amount_times_21_5_calculated() -> None:
    row = decision(YT, "2026-05-01", None, "37.21")
    item = _benefit(_file(*_earning("1000.00"), decisions=[row]), YT)
    assert item.status is BenefitStatus.PAID
    # 37,21 x 21,5 = 800,015, to the cent halves up.
    assert item.amount == cents("800.02")
    assert item.provenance is ProvenanceKind.CALCULATED


def test_a_different_amount_than_the_previous_months_is_changed() -> None:
    document = decision(HA, "2026-08-01", "2026-08-31", "455.00").document_id
    august = decision(HA, "2026-08-01", "2026-08-31", "455.00", document_id=document)
    later = decision(HA, "2026-09-01", "2027-04-30", "412.00", document_id=document)
    file = _file(*_earning("1000.00", month="2026-09"), decisions=[august, later])
    september = _benefit(file, HA, SEP)
    assert september.status is BenefitStatus.CHANGED
    assert september.amount == cents("412.00")
    assert september.basis[:2] == (ref(later), ref(august))
    assert _benefit(file, HA, OCT).status is BenefitStatus.PAID


def test_a_revision_is_changed_against_the_superseded_decision() -> None:
    old = decision(HA, "2026-01-01", "2026-12-31", "300.00", status=DecisionStatus.SUPERSEDED)
    new = decision(HA, "2026-10-01", "2027-09-30", "350.00", decided=date(2026, 9, 20))
    assert _benefit(_file(*_earning("1000.00"), decisions=[old, new]), HA).status is (
        BenefitStatus.CHANGED
    )
    same = decision(HA, "2026-10-01", "2027-09-30", "300.00", decided=date(2026, 9, 20))
    assert _benefit(_file(*_earning("1000.00"), decisions=[old, same]), HA).status is (
        BenefitStatus.PAID
    )


def test_a_first_decision_is_paid_not_changed() -> None:
    row = decision(HA, "2026-10-01", None, "350.00")
    assert _benefit(_file(*_earning("1000.00"), decisions=[row]), HA).status is BenefitStatus.PAID


def test_yleistuki_changes_with_its_daily_amount() -> None:
    old = decision(YT, "2026-05-01", "2026-09-30", "37.21")
    new = decision(YT, "2026-10-01", None, "30.00")
    item = _benefit(_file(*_earning("1000.00"), decisions=[old, new]), YT)
    assert item.status is BenefitStatus.CHANGED
    assert item.amount == cents("645.00")


def test_a_paid_toimeentulotuki_decision_is_paid() -> None:
    row = decision(TT, "2026-10-01", "2026-10-31", "312.45")
    item = _benefit(_file(*_earning("400.00"), decisions=[row]), TT)
    assert item.status is BenefitStatus.PAID and item.amount == cents("312.45")


# --- ended -------------------------------------------------------------------------------------


def test_a_decision_that_ended_before_the_month_is_ended() -> None:
    row = decision(HA, "2026-05-01", "2026-08-31", "300.00")
    # The estimate (312,90) would be maybe eligible: ended comes first (ADR-0028's order).
    item = _benefit(_file(*_earning("400.00"), decisions=[row]), HA)
    assert item.status is BenefitStatus.ENDED
    assert item.amount is None and item.provenance is None
    assert item.period == row.period and item.basis[0] == ref(row)
    assert item.estimate == cents("312.90")


def test_an_ended_row_with_a_future_granted_row_is_ended() -> None:
    # The latest decision in force so far ended; the one granted from November names the gap.
    ended = decision(HA, "2026-05-01", "2026-08-31", "300.00")
    future = decision(HA, "2026-11-01", None, "300.00")
    item = _benefit(_file(*_earning("400.00"), decisions=[ended, future]), HA)
    assert item.status is BenefitStatus.ENDED
    assert item.period == ended.period
    assert item.basis[:2] == (ref(ended), ref(future))


def test_a_decision_granted_from_a_later_month_is_not_maybe_eligible() -> None:
    # The estimate (312,90) is above zero, but a decision already grants it from November.
    future = decision(HA, "2026-11-01", None, "300.00")
    item = _benefit(_file(*_earning("400.00"), decisions=[future]), HA)
    assert item.status is BenefitStatus.NOT_RELEVANT
    assert item.estimate == cents("312.90")
    assert item.amount is None and item.period is None
    assert item.basis[0] == ref(future)


def test_a_superseded_future_decision_doesnt_hold_back_maybe_eligible() -> None:
    future = decision(HA, "2026-11-01", None, "300.00", status=DecisionStatus.SUPERSEDED)
    item = _benefit(_file(*_earning("400.00"), decisions=[future]), HA)
    assert item.status is BenefitStatus.MAYBE_ELIGIBLE


# --- maybe eligible and not relevant -----------------------------------------------------------


def test_housing_allowance_above_the_minimum_without_a_decision_is_maybe_eligible() -> None:
    facts = _earning("1000.00")
    item = _benefit(_file(*facts), HA)
    assert item.status is BenefitStatus.MAYBE_ELIGIBLE
    assert item.amount == cents("229.25") and item.provenance is ProvenanceKind.ESTIMATED
    assert item.period == OCTOBER
    # The facts the rules used.
    assert {ref(f) for f in facts} <= set(item.basis)


def test_housing_allowance_under_the_minimum_is_not_relevant() -> None:
    item = _benefit(_file(*_earning("1640.00")), HA)
    assert item.status is BenefitStatus.NOT_RELEVANT
    assert item.estimate == Money.zero()
    assert item.amount is None and item.provenance is None and item.period is None


def test_a_decision_paying_nothing_covers_the_month() -> None:
    row = decision(HA, "2026-09-01", None, "0.00")
    item = _benefit(_file(*_earning("400.00"), decisions=[row]), HA)
    assert item.status is BenefitStatus.NOT_RELEVANT


@pytest.mark.parametrize(
    ("situation", "receives", "status"),
    [
        ("unemployed", None, BenefitStatus.MAYBE_ELIGIBLE),
        ("part_time_work", False, BenefitStatus.MAYBE_ELIGIBLE),
        ("unemployed", True, BenefitStatus.NOT_RELEVANT),
        ("student", None, BenefitStatus.NOT_RELEVANT),
        ("full_time_work", None, BenefitStatus.NOT_RELEVANT),
        (None, None, BenefitStatus.NOT_RELEVANT),
    ],
)
def test_yleistuki_is_maybe_eligible_only_for_the_unemployed_and_part_time_not_receiving_it(
    situation: str | None, receives: bool | None, status: BenefitStatus
) -> None:
    extra = []
    if situation is not None:
        extra.append(fact("situation.main", situation))
    if receives is not None:
        extra.append(fact("benefits.receives_yleistuki", receives))
    item = _benefit(_file(*_earning("400.00", *extra)), YT)
    assert item.status is status
    if status is BenefitStatus.MAYBE_ELIGIBLE:
        assert item.amount == cents("600.07") and item.provenance is ProvenanceKind.ESTIMATED


def test_toimeentulotuki_is_maybe_eligible_when_expenses_exceed_income() -> None:
    item = _benefit(_file(*_earning("400.00")), TT)
    assert item.status is BenefitStatus.MAYBE_ELIGIBLE
    assert item.amount == cents("465.53") and item.provenance is ProvenanceKind.ESTIMATED
    assert _benefit(_file(*_earning("1000.00")), TT).status is BenefitStatus.NOT_RELEVANT


def test_toimeentulotuki_counts_housing_allowance_as_paid() -> None:
    row = decision(HA, "2026-09-01", None, "100.00")
    item = _benefit(_file(*_earning("400.00"), decisions=[row]), TT)
    # 1 178,43 - (400 + 100).
    assert item.amount == cents("678.43")
    income = item.trace.step("toimeentulotuki.income")
    paid = next(i for i in income.inputs if i.name == "housing_allowance")
    assert paid.value == MoneyValue(value=cents("100.00"))
    assert paid.provenance is ProvenanceKind.DOCUMENT and paid.sources == (ref(row),)


def test_a_yleistuki_recipients_payment_is_replaced_by_the_computed_amount() -> None:
    row = decision(YT, "2026-05-01", None, "37.21")
    payment = fact("income.other_monthly", cents("597.60"), month="2026-10")
    item = _benefit(_file(*_earning("1000.00", payment), decisions=[row]), HA)
    # Income 1 000 + 299,93 -> 1 300; 0,7 x (447 - 0,5 x (1 300 - 761)) = 124,25.
    assert item.estimate == cents("124.25")
    assert Assumption.OTHER_INCOME_IS_YLEISTUKI in item.trace.assumptions


# --- The reproduction check (D13) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "differs"),
    [("229.25", False), ("230.25", False), ("228.25", False), ("230.26", True), ("228.24", True)],
)
def test_a_housing_allowance_decision_differs_above_1_eur_a_month(
    amount: str, differs: bool
) -> None:
    row = decision(HA, "2026-09-01", None, amount, basis="1000.00")
    (reproduction,) = _assess(_file(*_earning("400.00"), decisions=[row])).reproductions
    assert reproduction.decision == ref(row) and reproduction.benefit is HA
    assert reproduction.month == SEP and reproduction.per_day is False
    assert reproduction.decision_amount == cents(amount)
    assert reproduction.calculated_amount == cents("229.25")
    assert reproduction.differs is differs
    assert reproduction.trace.benefit is HA and reproduction.trace.month == SEP


@pytest.mark.parametrize(
    ("daily", "differs"),
    [("30.23", False), ("30.24", False), ("30.22", False), ("30.25", True), ("30.21", True)],
)
def test_a_yleistuki_decision_differs_above_1_cent_a_day(daily: str, differs: bool) -> None:
    # 37,21 - 0,5 x 300 / 21,5 = 30,23.
    row = decision(YT, "2026-05-01", None, daily, basis="300.00")
    (reproduction,) = _assess(_file(*_earning("400.00"), decisions=[row])).reproductions
    assert reproduction.per_day is True and reproduction.month == date(2026, 5, 1)
    assert reproduction.calculated_amount == cents("30.23")
    assert reproduction.differs is differs


def test_a_yleistuki_decision_without_an_income_basis_is_the_full_daily_amount() -> None:
    row = decision(YT, "2026-05-01", None, "37.21")
    (reproduction,) = _assess(_file(*_earning("400.00"), decisions=[row])).reproductions
    assert reproduction.calculated_amount == cents("37.21") and not reproduction.differs


@pytest.mark.parametrize(
    "row",
    [
        decision(TT, "2026-10-01", "2026-10-31", "312.45", basis="980.00"),
        decision(
            HA, "2026-09-01", None, "412.00", basis="1650.00", status=DecisionStatus.SUPERSEDED
        ),
        decision(
            HA, "2026-09-01", None, "412.00", basis="1650.00", status=DecisionStatus.DISMISSED
        ),
        decision(HA, "2026-09-01", None, "412.00"),
        decision(HA, "2026-09-01", None, None, basis="1650.00"),
        decision(BenefitCode.OTHER, "2026-09-01", None, "100.00", basis="1650.00"),
    ],
    ids=["toimeentulotuki", "superseded", "dismissed", "no income basis", "no amount", "other"],
)
def test_other_decisions_are_not_compared(row: Decision) -> None:
    assert _assess(_file(*_earning("400.00"), decisions=[row])).reproductions == ()


def test_each_active_row_is_compared_in_period_order() -> None:
    later = decision(HA, "2026-09-01", "2027-04-30", "412.00", basis="1650.00")
    august = decision(HA, "2026-08-01", "2026-08-31", "455.00", basis="905.00")
    yleistuki = decision(YT, "2026-05-01", None, "37.21")
    reproductions = _assess(
        _file(*_earning("400.00"), decisions=[later, august, yleistuki])
    ).reproductions
    assert [r.decision for r in reproductions] == [ref(yleistuki), ref(august), ref(later)]


def test_differing_lists_the_rows_a_calculation_differs_finding_is_raised_for() -> None:
    # 400 EUR: 229,25 calculated (above); the yleistuki row reproduces 37,21 a day.
    differs = decision(HA, "2026-09-01", "2026-09-30", "300.00", basis="1000.00")
    reproduces = decision(HA, "2026-10-01", None, "229.25", basis="1000.00")
    yleistuki = decision(YT, "2026-05-01", None, "37.21")
    assessment = _assess(_file(*_earning("400.00"), decisions=[reproduces, differs, yleistuki]))
    assert len(assessment.reproductions) == 3
    assert [r.decision for r in assessment.differing()] == [ref(differs)]


def test_a_decision_without_the_facts_of_its_first_month_is_not_reproduced() -> None:
    rent = fact("housing.rent_monthly", cents("600.00"), valid_from=date(2026, 10, 1))
    row = decision(HA, "2026-09-01", None, "412.00", basis="1650.00")
    facts = [*household(rent=None), rent, wages("2026-10", "400.00")]
    (reproduction,) = _assess(_file(*facts, decisions=[row])).reproductions
    assert reproduction.calculated_amount is None and reproduction.differs is False
    assert reproduction.trace.reason is ReasonCode.MISSING_FACT
    assert reproduction.missing == ("housing.rent_monthly",)


# --- Refusals: never an exception --------------------------------------------------------------


def test_an_aland_municipality_gives_each_benefit_a_reason() -> None:
    facts = [*household(municipality="478"), wages("2026-10", "400.00")]
    row = decision(HA, "2026-09-01", None, "300.00", basis="400.00")
    assessment = _assess(_file(*facts, decisions=[row]))
    for item in assessment.benefits:
        assert item.trace.reason is ReasonCode.ALAND_MUNICIPALITY and item.estimate is None
    assert assessment.benefit(YT).status is BenefitStatus.NOT_RELEVANT
    assert assessment.benefit(TT).status is BenefitStatus.NOT_RELEVANT
    # A decision is still paid; its reproduction is refused.
    assert assessment.benefit(HA).status is BenefitStatus.PAID
    (reproduction,) = assessment.reproductions
    assert reproduction.trace.reason is ReasonCode.ALAND_MUNICIPALITY
    assert reproduction.calculated_amount is None and not reproduction.differs


@pytest.mark.parametrize(
    ("facts", "missing"),
    [
        ([*household(rent=None), wages("2026-10", "400.00")], ("housing.rent_monthly",)),
        ([*household(municipality=None), wages("2026-10", "400.00")], ("housing.municipality",)),
        (household(), ("income.earned_monthly_gross",)),
    ],
    ids=["no rent", "no municipality", "no income"],
)
def test_a_missing_fact_gives_each_benefit_a_reason(
    facts: list[Fact], missing: tuple[str, ...]
) -> None:
    row = decision(YT, "2026-05-01", None, "37.21")
    assessment = _assess(_file(*facts, decisions=[row]))
    for item in assessment.benefits:
        assert item.trace.reason is ReasonCode.MISSING_FACT and item.trace.steps == ()
        assert item.missing == missing and item.estimate is None
    assert assessment.benefit(YT).status is BenefitStatus.PAID
    assert assessment.benefit(HA).status is BenefitStatus.NOT_RELEVANT
    assert assessment.benefit(TT).status is BenefitStatus.NOT_RELEVANT


def test_a_month_without_parameters_gives_each_benefit_a_reason() -> None:
    month = date(2025, 6, 1)
    facts = [*household(), wages("2025-06", "400.00")]
    assessment = _assess(_file(*facts), month)
    for item in assessment.benefits:
        assert item.trace.reason is ReasonCode.MISSING_PARAMETER
        assert item.status is BenefitStatus.NOT_RELEVANT
        assert len(item.missing) == 1 and item.missing[0].startswith("yleistuki.")


def test_a_paid_yleistuki_in_a_month_without_parameters_has_no_amount() -> None:
    row = decision(YT, "2025-05-01", None, "37.21")
    facts = [*household(), wages("2025-06", "400.00")]
    item = _benefit(_file(*facts, decisions=[row]), YT, date(2025, 6, 1))
    assert item.status is BenefitStatus.PAID
    assert item.amount is None and item.provenance is None
    assert "yleistuki.days_per_month" in item.missing


def test_an_unread_previous_amount_is_not_a_change() -> None:
    old = decision(HA, "2026-05-01", "2026-09-30", None)
    new = decision(HA, "2026-10-01", None, "350.00")
    item = _benefit(_file(*_earning("1000.00"), decisions=[old, new]), HA)
    assert item.status is BenefitStatus.PAID


def test_a_familys_toimeentulotuki_says_child_benefit_counts_only_as_recorded() -> None:
    facts = [*household(children=1), wages("2026-10", "400.00")]
    assessment = _assess(_file(*facts))
    toimeentulotuki = assessment.benefit(TT).trace.assumptions
    assert Assumption.CHILD_BENEFIT_AS_RECORDED in toimeentulotuki
    assert Assumption.CHILD_BENEFIT_AS_RECORDED not in assessment.benefit(HA).trace.assumptions


def test_the_assessment_round_trips_through_json() -> None:
    row = decision(HA, "2026-09-01", None, "412.00", basis="1650.00")
    assessment = _assess(_file(*_earning("400.00"), decisions=[row]))
    dumped = assessment.model_dump(mode="json")
    assert Assessment.model_validate(dumped) == assessment
    for item in assessment.benefits:
        assert Trace.model_validate(item.trace.to_json()) == item.trace
