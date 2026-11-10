"""The case file → `MonthInputs` (task 6.6; ADR-0028 "Inputs from the case file", D11, D16, D17):
confirmed facts valid in the month, each value with its provenance and fact; income of the month
or the latest month with income, carried forward; the yleistuki payment of a recipient; the
payslip's withholding rate; and the inputs of a decision's first month on its own income basis
(D13). TEST values."""

from datetime import date
from decimal import Decimal

import pytest
from case_support import (
    TAMPERE,
    case,
    cents,
    decision,
    fact,
    household,
    other_income,
    payslip,
    rate,
    ref,
    wages,
)

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.models import Decision, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DecisionStatus, FactStatus
from raindeer.domain.values import Money
from raindeer.engines.rules.case_inputs import (
    MissingFactsError,
    covering_decision,
    decision_inputs,
    month_inputs,
    receives_yleistuki,
    withholding_rate,
)
from raindeer.engines.rules.inputs import Assumption, Earner, IncomeComponent, IncomeKind

OCT = date(2026, 10, 1)
SEP = date(2026, 9, 1)


def _income(inputs_income: tuple[IncomeComponent, ...]) -> dict[str, Money]:
    return {c.name: c.amount for c in inputs_income}


# --- Facts valid in the month ------------------------------------------------------------------


def test_the_month_reads_the_confirmed_facts_with_their_provenance_and_fact() -> None:
    facts = household(rent="780.00", utilities="25.00")
    earned = wages("2026-10", "812.50")
    inputs = month_inputs(case(facts, earned), OCT)

    adults, children, rent, utilities, municipality = facts
    assert inputs.month == OCT
    assert inputs.municipality.value == TAMPERE
    assert inputs.municipality.sources == (ref(municipality),)
    assert inputs.municipality.provenance is ProvenanceKind.USER
    assert (inputs.adults.value, inputs.children.value) == (1, 0)
    assert inputs.adults.sources == (ref(adults),)
    assert inputs.children.sources == (ref(children),)
    assert inputs.rent.value == cents("780.00") and inputs.rent.sources == (ref(rent),)
    assert inputs.utilities.value == cents("25.00")
    assert inputs.utilities.sources == (ref(utilities),)
    assert inputs.income == (
        IncomeComponent(
            kind=IncomeKind.WAGES,
            earner=Earner.APPLICANT,
            amount=cents("812.50"),
            provenance=ProvenanceKind.USER,
            sources=(ref(earned),),
        ),
    )
    assert inputs.health_expense is None and inputs.withholding_rate is None


def test_utilities_mean_water_paid_separately_and_heating_in_the_rent() -> None:
    inputs = month_inputs(case(household(utilities="25.00"), wages("2026-10", "0")), OCT)
    assert inputs.water_paid_separately.value is True
    assert inputs.heating_paid_separately.value is False
    assert inputs.water_paid_separately.sources == inputs.utilities.sources
    assert Assumption.WATER_AND_HEATING_FROM_UTILITIES in inputs.assumptions


@pytest.mark.parametrize("utilities", [None, "0.00"])
def test_no_utilities_mean_water_and_heating_in_the_rent(utilities: str | None) -> None:
    inputs = month_inputs(case(household(utilities=utilities), wages("2026-10", "0")), OCT)
    assert inputs.utilities.value == Money.zero()
    assert inputs.water_paid_separately.value is False
    assert inputs.heating_paid_separately.value is False
    assert Assumption.WATER_AND_HEATING_FROM_UTILITIES in inputs.assumptions
    if utilities is None:
        # Onboarding: "leave this out if these are included in your rent".
        assert inputs.utilities.provenance is ProvenanceKind.UNKNOWN
        assert inputs.utilities.sources == ()


@pytest.mark.parametrize(
    "status", [FactStatus.PROPOSED, FactStatus.DISMISSED, FactStatus.SUPERSEDED]
)
def test_only_confirmed_facts_count(status: FactStatus) -> None:
    other = fact("housing.rent_monthly", cents("999.00"), status=status)
    inputs = month_inputs(case(household(rent="600.00"), other, wages("2026-10", "0")), OCT)
    assert inputs.rent.value == cents("600.00")


@pytest.mark.parametrize(
    ("valid_from", "valid_to", "counts"),
    [
        (None, None, True),
        (date(2026, 10, 31), None, True),
        (None, date(2026, 10, 1), True),
        (date(2026, 11, 1), None, False),
        (None, date(2026, 9, 30), False),
    ],
)
def test_a_fact_counts_when_its_validity_overlaps_the_month(
    valid_from: date | None, valid_to: date | None, counts: bool
) -> None:
    rent = fact("housing.rent_monthly", cents("700.00"), valid_from=valid_from, valid_to=valid_to)
    facts = case(household(rent=None), rent, wages("2026-10", "0"))
    if counts:
        assert month_inputs(facts, OCT).rent.value == cents("700.00")
    else:
        with pytest.raises(MissingFactsError) as missing:
            month_inputs(facts, OCT)
        assert missing.value.keys == ("housing.rent_monthly",)


def test_of_two_confirmed_facts_valid_in_the_month_the_later_starting_one_counts() -> None:
    old = fact("housing.rent_monthly", cents("600.00"), valid_to=date(2026, 10, 14))
    new = fact("housing.rent_monthly", cents("650.00"), valid_from=date(2026, 10, 15))
    inputs = month_inputs(case(household(rent=None), old, new, wages("2026-10", "0")), OCT)
    assert inputs.rent.value == cents("650.00") and inputs.rent.sources == (ref(new),)


# --- Missing facts -----------------------------------------------------------------------------


def test_missing_facts_are_named_together() -> None:
    facts = case(household(rent=None, municipality=None))
    with pytest.raises(MissingFactsError) as missing:
        month_inputs(facts, OCT)
    assert missing.value.keys == (
        "housing.municipality",
        "housing.rent_monthly",
        "income.earned_monthly_gross",
    )
    assert missing.value.month == OCT


def test_a_household_without_adults_is_a_missing_fact() -> None:
    with pytest.raises(MissingFactsError) as missing:
        month_inputs(case(household(adults=0), wages("2026-10", "0")), OCT)
    assert missing.value.keys == ("household.adults",)


def test_a_municipality_that_is_no_municipality_number_is_a_missing_fact() -> None:
    with pytest.raises(MissingFactsError) as missing:
        month_inputs(case(household(municipality="tampere"), wages("2026-10", "0")), OCT)
    assert missing.value.keys == ("housing.municipality",)


# --- Income: the month, else the latest month with income (D17) ------------------------------


def test_the_months_earned_and_other_income_count() -> None:
    facts = case(household(), wages("2026-10", "500.00"), other_income("2026-10", "120.00"))
    inputs = month_inputs(facts, OCT)
    assert _income(inputs.income) == {
        "income.applicant.wages": cents("500.00"),
        "income.applicant.other": cents("120.00"),
    }
    assert Assumption.INCOME_CARRIED_FORWARD not in inputs.assumptions


def test_without_income_in_the_month_the_latest_month_with_income_is_carried_forward() -> None:
    august = wages("2026-08", "905.00")
    september = [wages("2026-09", "812.50"), other_income("2026-09", "100.00")]
    later = wages("2026-11", "2000.00")
    inputs = month_inputs(case(household(), august, september, later), OCT)
    assert _income(inputs.income) == {
        "income.applicant.wages": cents("812.50"),
        "income.applicant.other": cents("100.00"),
    }
    assert {s for c in inputs.income for s in c.sources} == {ref(f) for f in september}
    assert Assumption.INCOME_CARRIED_FORWARD in inputs.assumptions


def test_a_reported_zero_is_income_of_the_month() -> None:
    facts = case(household(), wages("2026-09", "812.50"), wages("2026-10", "0"))
    inputs = month_inputs(facts, OCT)
    assert _income(inputs.income) == {"income.applicant.wages": Money.zero()}
    assert Assumption.INCOME_CARRIED_FORWARD not in inputs.assumptions


def test_no_income_recorded_up_to_the_month_is_a_missing_fact() -> None:
    with pytest.raises(MissingFactsError) as missing:
        month_inputs(case(household(), wages("2026-11", "500.00")), OCT)
    assert missing.value.keys == ("income.earned_monthly_gross",)


def test_the_other_members_income_counts_as_their_other_income() -> None:
    others = fact("household.others_income_monthly_gross", cents("2000.00"))
    inputs = month_inputs(case(household(adults=2), wages("2026-10", "500.00"), others), OCT)
    assert (
        IncomeComponent(
            kind=IncomeKind.OTHER,
            earner=Earner.OTHER_MEMBERS,
            amount=cents("2000.00"),
            provenance=ProvenanceKind.USER,
            sources=(ref(others),),
        )
        in inputs.income
    )


# --- The yleistuki payment of a recipient (D17) ------------------------------------------------


def test_a_recipients_other_income_is_the_yleistuki_payment() -> None:
    payment = other_income("2026-10", "597.60")
    yleistuki = decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21")
    facts = case(household(), wages("2026-10", "812.50"), payment, decisions=[yleistuki])
    assert receives_yleistuki(facts, OCT)
    inputs = month_inputs(facts, OCT)
    assert _income(inputs.income) == {
        "income.applicant.wages": cents("812.50"),
        "income.applicant.yleistuki": cents("597.60"),
    }
    assert Assumption.OTHER_INCOME_IS_YLEISTUKI in inputs.assumptions


def test_the_users_answer_makes_a_recipient_without_a_decision() -> None:
    answer = fact("benefits.receives_yleistuki", True)
    facts = case(household(), other_income("2026-10", "500.00"), answer)
    assert receives_yleistuki(facts, OCT)
    assert _income(month_inputs(facts, OCT).income) == {
        "income.applicant.yleistuki": cents("500.00")
    }


@pytest.mark.parametrize(
    "decisions",
    [
        [],
        [decision(BenefitCode.YLEISTUKI, "2026-05-01", "2026-09-30", "37.21")],
        [decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "0.00")],
        [
            decision(
                BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21", status=DecisionStatus.SUPERSEDED
            )
        ],
        [decision(BenefitCode.HOUSING_ALLOWANCE, "2026-05-01", None, "300.00")],
    ],
    ids=["none", "ended", "zero", "superseded", "another benefit"],
)
def test_without_a_paying_decision_or_a_yes_other_income_stays_other(
    decisions: list[Decision],
) -> None:
    answer = fact("benefits.receives_yleistuki", False)
    facts = case(household(), other_income("2026-10", "500.00"), answer, decisions=decisions)
    assert not receives_yleistuki(facts, OCT)
    inputs = month_inputs(facts, OCT)
    assert _income(inputs.income) == {"income.applicant.other": cents("500.00")}
    assert Assumption.OTHER_INCOME_IS_YLEISTUKI not in inputs.assumptions


def test_the_decision_covering_the_month_is_the_latest_starting_active_one() -> None:
    august = decision(BenefitCode.HOUSING_ALLOWANCE, "2026-08-01", "2026-08-31", "455.00")
    later = decision(BenefitCode.HOUSING_ALLOWANCE, "2026-09-01", "2027-04-30", "412.00")
    old = decision(
        BenefitCode.HOUSING_ALLOWANCE,
        "2026-01-01",
        "2026-12-31",
        "300.00",
        status=DecisionStatus.SUPERSEDED,
    )
    facts = case(decisions=[august, later, old])
    assert covering_decision(facts, BenefitCode.HOUSING_ALLOWANCE, OCT) == later
    assert covering_decision(facts, BenefitCode.HOUSING_ALLOWANCE, date(2026, 8, 1)) == august
    assert covering_decision(facts, BenefitCode.HOUSING_ALLOWANCE, date(2026, 7, 1)) is None
    assert covering_decision(facts, BenefitCode.YLEISTUKI, OCT) is None


# --- Health expense, children, the withholding rate -------------------------------------------


def _expense(amount: str, kind: str, day: date) -> list[Fact]:
    return [
        fact("expenses.large_recent_amount", cents(amount), valid_from=day),
        fact("expenses.large_recent_kind", kind, valid_from=day),
    ]


@pytest.mark.parametrize("kind", ["health_care", "dental"])
def test_a_health_expense_dated_in_the_month_counts(kind: str) -> None:
    expense = _expense("1245.60", kind, date(2026, 10, 22))
    inputs = month_inputs(case(household(), wages("2026-10", "0"), expense), OCT)
    assert inputs.health_expense is not None
    assert inputs.health_expense.value == cents("1245.60")
    assert inputs.health_expense.sources == tuple(ref(f) for f in expense)


@pytest.mark.parametrize(
    ("kind", "day"),
    [("housing", date(2026, 10, 5)), ("dental", date(2026, 9, 22)), ("other", date(2026, 10, 1))],
)
def test_other_expenses_or_months_dont_count(kind: str, day: date) -> None:
    expense = _expense("186.40", kind, day)
    inputs = month_inputs(case(household(), wages("2026-10", "0"), expense), OCT)
    assert inputs.health_expense is None


def test_an_undated_expense_doesnt_count() -> None:
    undated = [
        fact("expenses.large_recent_amount", cents("300.00")),
        fact("expenses.large_recent_kind", "dental"),
    ]
    inputs = month_inputs(case(household(), wages("2026-10", "0"), undated), OCT)
    assert inputs.health_expense is None


def test_children_mean_child_benefit_counts_only_as_recorded() -> None:
    with_children = month_inputs(case(household(children=2), wages("2026-10", "0")), OCT)
    assert Assumption.CHILD_BENEFIT_AS_RECORDED in with_children.assumptions
    without = month_inputs(case(household(), wages("2026-10", "0")), OCT)
    assert Assumption.CHILD_BENEFIT_AS_RECORDED not in without.assumptions


def test_the_case_files_withholding_rate_is_passed_on() -> None:
    withholding = rate("0.185")
    inputs = month_inputs(case(household(), wages("2026-10", "0"), withholding=withholding), OCT)
    assert inputs.withholding_rate == withholding


def test_the_withholding_rate_is_the_payslips_withholding_tax_over_gross() -> None:
    extraction = payslip("812.50", ["150.31"])
    found = withholding_rate(extraction)
    assert found is not None
    # Exactly as the payslip has it, unrounded: 150,31 / 812,50.
    assert found.value == Decimal(15031) / Decimal(81250)
    assert found.provenance is ProvenanceKind.DOCUMENT
    assert found.sources == (ObjectRef(type=ObjectType.EXTRACTION, id=extraction.id),)


def test_several_withholding_lines_add_up_and_none_is_a_zero_rate() -> None:
    two = withholding_rate(payslip("1000.00", ["100.00", "50.00"]))
    assert two is not None and two.value == Decimal("0.15")
    none = withholding_rate(payslip("1000.00", []))
    assert none is not None and none.value == Decimal(0)


@pytest.mark.parametrize(
    ("gross", "withheld"),
    [(None, ["10.00"]), ("0.00", []), ("100.00", [None]), ("100.00", ["100.00"])],
    ids=["no gross", "zero gross", "unread withholding", "all withheld"],
)
def test_a_payslip_without_a_usable_rate_gives_none(
    gross: str | None, withheld: list[str | None]
) -> None:
    assert withholding_rate(payslip(gross, withheld)) is None


# --- A decision's first month on its own basis (D13) ------------------------------------------


def test_a_housing_allowance_decision_is_read_on_its_income_basis_and_the_facts_then() -> None:
    rent = fact("housing.rent_monthly", cents("780.00"), valid_from=date(2026, 5, 1))
    later_rent = fact("housing.rent_monthly", cents("900.00"), valid_from=date(2026, 11, 1))
    row = decision(
        BenefitCode.HOUSING_ALLOWANCE, "2026-09-01", "2027-04-30", "412.00", basis="1650.00"
    )
    facts = case(
        household(rent=None, utilities="25.00"),
        rent,
        later_rent,
        wages("2026-09", "812.50"),
        decisions=[row],
    )
    inputs = decision_inputs(facts, row)
    assert inputs.month == SEP
    assert inputs.rent.value == cents("780.00")
    assert inputs.water_paid_separately.value is True
    assert inputs.income == (
        IncomeComponent(
            kind=IncomeKind.OTHER,
            earner=Earner.APPLICANT,
            amount=cents("1650.00"),
            provenance=ProvenanceKind.DOCUMENT,
            sources=(ref(row),),
        ),
    )
    assert inputs.withholding_rate is None and inputs.health_expense is None


def test_a_yleistuki_decision_is_read_on_its_wages_basis_or_none() -> None:
    stated = decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "30.00", basis="300.00")
    unstated = decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21")
    facts = case(household(), decisions=[stated, unstated])
    assert _income(decision_inputs(facts, stated).income) == {
        "income.applicant.wages": cents("300.00")
    }
    assert decision_inputs(facts, unstated).income == ()


def test_a_yleistuki_decision_doesnt_need_a_rent() -> None:
    row = decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21")
    inputs = decision_inputs(case(household(rent=None), decisions=[row]), row)
    assert inputs.rent.value == Money.zero()
    assert inputs.rent.provenance is ProvenanceKind.UNKNOWN and inputs.rent.sources == ()


def test_a_yleistuki_decision_still_needs_its_municipality() -> None:
    row = decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21")
    with pytest.raises(MissingFactsError) as missing:
        decision_inputs(case(household(rent=None, municipality=None), decisions=[row]), row)
    assert missing.value.keys == ("housing.municipality",)


def test_a_corrected_income_basis_is_the_users() -> None:
    row = decision(
        BenefitCode.HOUSING_ALLOWANCE,
        "2026-09-01",
        None,
        "412.00",
        basis="1650.00",
        corrected=[DecisionField.INCOME_BASIS_MONTHLY],
    )
    inputs = decision_inputs(case(household(), decisions=[row]), row)
    assert inputs.income[0].provenance is ProvenanceKind.USER


def test_a_decisions_first_month_without_the_facts_is_missing_them() -> None:
    rent = fact("housing.rent_monthly", cents("780.00"), valid_from=date(2026, 10, 1))
    row = decision(BenefitCode.HOUSING_ALLOWANCE, "2026-09-01", None, "412.00", basis="1650.00")
    with pytest.raises(MissingFactsError) as missing:
        decision_inputs(case(household(rent=None), rent, decisions=[row]), row)
    assert missing.value.keys == ("housing.rent_monthly",)
    assert missing.value.month == SEP
