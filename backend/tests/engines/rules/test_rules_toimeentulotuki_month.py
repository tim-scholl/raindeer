"""The three benefits of one month with their interactions (task 6.5, ADR-0028, D17, D11):
yleistuki from wages → housing allowance counting the gross yleistuki → toimeentulotuki counting
both, net, on an Aleksi-like household (synthetic, TEST).

Tampere, one adult, rent 780 + water 20, part-time wages 812,50, a payslip withholding 18 %, a
health expense of 45 in the month, and the yleistuki decision's payment of 597,60 recorded as his
other income (D17: replaced by the computed amount).
- yleistuki: 37,21 - 0,5 x 812,50 / 21,5 = 18,31 a day; x 21,5 = 393,67;
- housing allowance: income 812,50 + 393,67 = 1 206,17 -> 1 206; cap 447; deductible
  0,5 x (1 206 - 761) = 222,50; 0,7 x (447 - 222,50) = 157,15;
- toimeentulotuki: 578,43 + 780 + 20 + 45 = 1 423,43; net 1 206,17 x 0,82 = 989,06; + 157,15 =
  1 146,21; 277,22 (rent above Tampere's norm 589, counted in full with the note).
"""

from decimal import Decimal

from rules_support import given, money, month_inputs, rule_parameters

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules.inputs import (
    Assumption,
    Earner,
    IncomeComponent,
    IncomeKind,
    InputValue,
    MonthInputs,
)
from raindeer.engines.rules.month import MonthResults, compute_month
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.trace import ReasonCode, Trace


def _aleksi_like(*, yleistuki: float | None = 597.60, municipality: str = "837") -> MonthInputs:
    gross: dict[str, float] = {"wages": 812.50}
    if yleistuki is not None:
        gross["yleistuki"] = yleistuki
    inputs = month_inputs(
        month="2026-11",
        municipality=municipality,
        adults=1,
        children=0,
        rent=780.00,
        water_separately=True,
        heating_separately=False,
        gross_income=gross,
    )
    return inputs.evolve(
        utilities=given(money(20)),
        health_expense=given(money(45)),
        withholding_rate=InputValue[Decimal](
            value=Decimal("0.18"), provenance=ProvenanceKind.DOCUMENT
        ),
        assumptions=frozenset(
            {Assumption.WATER_AND_HEATING_FROM_UTILITIES, Assumption.OTHER_INCOME_IS_YLEISTUKI}
        ),
    )


def _compute(inputs: MonthInputs, **options: bool) -> MonthResults:
    return compute_month(inputs, rule_parameters(inputs.month), REFERENCE_TABLES, **options)


def _step_money(trace: Trace, code: str) -> Money:
    result = trace.step(code).result
    assert isinstance(result, MoneyValue), code
    return result.value


def test_the_month_of_an_aleksi_like_household() -> None:
    results = _compute(_aleksi_like())
    assert results.yleistuki.benefit is BenefitCode.YLEISTUKI
    assert results.yleistuki.amount == money("393.67")
    assert _step_money(results.yleistuki.trace, "yleistuki.daily") == money("18.31")

    housing = results.housing_allowance
    assert housing.benefit is BenefitCode.HOUSING_ALLOWANCE
    assert housing.amount == money("157.15")
    assert _step_money(housing.trace, "housing_allowance.income") == money(1206)
    # The recorded payment is replaced by the computed gross yleistuki (D17).
    income = housing.trace.step("housing_allowance.income")
    assert [(i.name, i.value, i.provenance) for i in income.inputs] == [
        ("income.applicant.wages", MoneyValue(value=money("812.50")), ProvenanceKind.USER),
        (
            "income.applicant.yleistuki",
            MoneyValue(value=money("393.67")),
            ProvenanceKind.CALCULATED,
        ),
    ]

    social = results.toimeentulotuki
    assert social.benefit is BenefitCode.TOIMEENTULOTUKI
    assert social.amount == money("277.22")
    trace = social.trace
    assert _step_money(trace, "toimeentulotuki.expenses") == money("1423.43")
    assert _step_money(trace, "toimeentulotuki.net_income") == money("989.06")
    assert _step_money(trace, "toimeentulotuki.income") == money("1146.21")
    allowance = trace.step("toimeentulotuki.income").inputs[1]
    assert allowance.name == "housing_allowance"
    assert allowance.value == MoneyValue(value=money("157.15"))
    assert allowance.provenance is ProvenanceKind.CALCULATED
    assert {
        Assumption.RENT_ABOVE_NORM,
        Assumption.NET_FROM_PAYSLIP_RATE,
        Assumption.OTHER_INCOME_IS_YLEISTUKI,
        Assumption.NO_ASSETS,
    } <= set(trace.assumptions)
    assert Assumption.NOT_LIVING_WITH_PARENTS in results.yleistuki.trace.assumptions


def test_without_yleistuki_the_computed_amount_isnt_counted() -> None:
    results = _compute(_aleksi_like(yleistuki=None))
    # Computed for the record (e.g. "maybe eligible"), not counted as income.
    assert results.yleistuki.amount == money("393.67")
    # Housing allowance on wages only: 812,50 -> 813; 0,5 x (813 - 761) = 26; 0,7 x 421 = 294,70.
    assert results.housing_allowance.amount == money("294.70")
    # 1 423,43 - (812,50 x 0,82 = 666,25 + 294,70) = 462,48.
    assert results.toimeentulotuki.amount == money("462.48")


def test_receiving_yleistuki_can_be_stated() -> None:
    with_flag = _compute(_aleksi_like(yleistuki=None), receives_yleistuki=True)
    recorded = _compute(_aleksi_like())
    assert with_flag.housing_allowance.amount == recorded.housing_allowance.amount
    assert with_flag.toimeentulotuki.amount == recorded.toimeentulotuki.amount
    # Not receiving it: the inputs' income counts as recorded (the 597,60 payment).
    as_recorded = _compute(_aleksi_like(), receives_yleistuki=False)
    housing_income = as_recorded.housing_allowance.trace.step("housing_allowance.income")
    assert housing_income.result == MoneyValue(value=money(1410))
    assert as_recorded.housing_allowance.amount == money("85.75")


def test_other_members_income_is_kept() -> None:
    inputs = _aleksi_like()
    other = IncomeComponent(
        kind=IncomeKind.YLEISTUKI,
        earner=Earner.OTHER_MEMBERS,
        amount=money(300),
        provenance=ProvenanceKind.USER,
        sources=(),
    )
    couple = inputs.evolve(adults=given(2), income=(*inputs.income, other))
    income = _compute(couple).housing_allowance.trace.step("housing_allowance.income")
    assert [i.name for i in income.inputs] == [
        "income.applicant.wages",
        "income.other_members.yleistuki",
        "income.applicant.yleistuki",
    ]
    assert income.result == MoneyValue(value=money(1506))


def test_the_replaced_payment_keeps_no_document_source() -> None:
    inputs = _aleksi_like()
    wages, payment = inputs.income
    ref = ObjectRef.model_validate(
        {"type": "decision", "id": "01890a5d-ac96-774b-bcce-b302099a8057"}
    )
    sourced = inputs.evolve(income=(wages, payment.evolve(sources=(ref,))))
    income = _compute(sourced).housing_allowance.trace.step("housing_allowance.income")
    computed = income.inputs[-1]
    assert computed.provenance is ProvenanceKind.CALCULATED
    assert computed.sources == ()


def test_a_refused_month_refuses_all_three() -> None:
    results = _compute(_aleksi_like(municipality="478"))
    for result in (results.yleistuki, results.housing_allowance, results.toimeentulotuki):
        assert result.amount is None
        assert result.reason is ReasonCode.ALAND_MUNICIPALITY


def test_the_results_are_of_the_month() -> None:
    results = _compute(_aleksi_like())
    assert [r.month for r in results.all] == [results.yleistuki.month] * 3
    assert [r.benefit for r in results.all] == [
        BenefitCode.YLEISTUKI,
        BenefitCode.HOUSING_ALLOWANCE,
        BenefitCode.TOIMEENTULOTUKI,
    ]
