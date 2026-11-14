"""The rules engine's core (task 6.4, ADR-0028): rounding, `RuleParameters` from served
parameters (D15, D19), `MonthInputs` and the JSON-serialisable trace."""

import json
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError
from rules_support import given, money, month_inputs, rule_parameters, served_parameters

from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    ParameterUnit,
    ServedParameter,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import CodeValue, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.housing_allowance import compute as compute_housing_allowance
from raindeer.engines.rules.inputs import Assumption, InputValue, MonthInputs
from raindeer.engines.rules.params import (
    REFERENCE_TABLES,
    MissingParameterError,
    ParameterUnitError,
    RuleParameters,
)
from raindeer.engines.rules.reference import TABLE_VERSION
from raindeer.engines.rules.rounding import euros, fraction, to_cents, to_full_euros
from raindeer.engines.rules.trace import (
    RateValue,
    ReasonCode,
    Result,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
)

NOVEMBER = date(2026, 11, 1)
JANUARY_2027 = date(2027, 1, 1)
SOURCE = CorpusParameterSource(section_version_id="0192f0c0-0000-7000-8000-000000000001")


def _served(
    name: str, value: str, valid_from: date, valid_to: date | None = None, unit: str = "eur"
) -> ServedParameter:
    return ServedParameter(
        name=name,
        value=Decimal(value),
        unit=ParameterUnit(unit),
        valid_from=valid_from,
        valid_to=valid_to,
        source=SOURCE,
        source_quote=f"TEST {value}",
        reviewed_by="owner",
        reviewed_on=date(2026, 11, 10),
    )


def test_rules_version_is_the_seed_and_table_date() -> None:
    assert RULES_VERSION == "2026-11-10"
    assert REFERENCE_TABLES.version == TABLE_VERSION


# Rounding (938/2014 § 52; halves up).


@pytest.mark.parametrize(
    ("amount", "cents"),
    [
        ("85.75", 8575),
        ("210.105", 21011),  # half up
        ("210.1049", 21010),
        ("1.745", 175),
        ("0", 0),
        ("-0.005", -1),
    ],
)
def test_to_cents_rounds_halves_up(amount: str, cents: int) -> None:
    assert to_cents(Decimal(amount)) == Money(cents=cents)


@pytest.mark.parametrize(
    ("amount", "cents"),
    [("1410.10", 141000), ("1000.49", 100000), ("1000.50", 100100), ("1000.99", 100100)],
)
def test_to_full_euros_rounds_halves_up(amount: str, cents: int) -> None:
    assert to_full_euros(Decimal(amount)) == Money(cents=cents)


def test_euros_and_fraction() -> None:
    assert euros(Money(cents=44450)) == Decimal("444.50")
    assert fraction(Decimal("70")) == Decimal("0.70")
    assert fraction(Decimal("72.2")) == Decimal("0.722")


# RuleParameters (D15, D19).


def test_parameters_in_force_are_typed_with_their_source() -> None:
    params = rule_parameters(NOVEMBER)
    support = params.percent("housing_allowance.support_rate")
    assert support.value == Decimal("70")
    assert support.fraction == Decimal("0.7")
    assert isinstance(support.source, CorpusParameterSource)
    assert not support.assumed_unchanged
    water = params.eur("housing_allowance.water_per_person")
    assert water.money == Money(cents=2000)
    assert isinstance(water.source, ExternalParameterSource)
    assert water.source.snapshot == "kela/asumismenojen-ylarajat.txt"
    assert params.days("yleistuki.days_per_month").value == Decimal("21.5")
    assert params.assumed_unchanged == frozenset()


def test_the_period_in_force_is_chosen() -> None:
    assert rule_parameters(date(2026, 2, 1)).eur(
        "toimeentulotuki.basic_amount_single"
    ).money == Money(cents=59632)
    assert rule_parameters(date(2026, 3, 1)).eur(
        "toimeentulotuki.basic_amount_single"
    ).money == Money(cents=57843)


def test_after_the_last_period_the_last_value_is_assumed_unchanged() -> None:
    params = rule_parameters(JANUARY_2027)
    base = params.eur("housing_allowance.full_support_income_base")
    assert base.value == Decimal("667")
    assert base.assumed_unchanged
    assert base.valid_to == JANUARY_2027
    # An open-ended period is simply in force.
    assert not params.percent("housing_allowance.support_rate").assumed_unchanged
    assert "housing_allowance.full_support_income_base" in params.assumed_unchanged
    assert "housing_allowance.support_rate" not in params.assumed_unchanged


def test_a_missing_parameter_is_named() -> None:
    params = RuleParameters.for_month(NOVEMBER, ())
    with pytest.raises(MissingParameterError, match=r"housing_allowance\.support_rate") as error:
        params.percent("housing_allowance.support_rate")
    assert error.value.name == "housing_allowance.support_rate"
    assert error.value.month == NOVEMBER


def test_a_parameter_only_in_force_later_is_missing() -> None:
    params = RuleParameters.for_month(
        date(2026, 4, 1), [_served("yleistuki.full_daily", "37.21", date(2026, 5, 1))]
    )
    with pytest.raises(MissingParameterError, match=r"yleistuki\.full_daily"):
        params.eur("yleistuki.full_daily")


def test_the_latest_ended_period_is_carried_forward() -> None:
    params = RuleParameters.for_month(
        date(2027, 3, 1),
        [
            _served("test_rules.amount", "10", date(2026, 1, 1), date(2026, 3, 1)),
            _served("test_rules.amount", "12", date(2026, 3, 1), date(2027, 1, 1)),
        ],
    )
    carried = params.eur("test_rules.amount")
    assert carried.value == Decimal("12")
    assert carried.assumed_unchanged


def test_overlapping_periods_in_force_are_refused() -> None:
    with pytest.raises(ValueError, match=r"test_rules\.amount"):
        RuleParameters.for_month(
            NOVEMBER,
            [
                _served("test_rules.amount", "10", date(2026, 1, 1)),
                _served("test_rules.amount", "12", date(2026, 6, 1)),
            ],
        )


def test_the_unit_is_checked() -> None:
    params = rule_parameters(NOVEMBER)
    with pytest.raises(ParameterUnitError, match=r"housing_allowance\.support_rate"):
        params.eur("housing_allowance.support_rate")
    with pytest.raises(ParameterUnitError):
        params.percent("housing_allowance.water_per_person")


def test_the_month_is_a_first_day() -> None:
    with pytest.raises(ValueError, match="first day"):
        RuleParameters.for_month(date(2026, 11, 10), served_parameters())


# MonthInputs.


def _inputs(**changes: object) -> MonthInputs:
    base = month_inputs(
        month="2026-11",
        municipality="837",
        adults=1,
        children=0,
        rent=780,
        water_separately=True,
        heating_separately=False,
        gross_income={"wages": 812.50, "yleistuki": 597.60},
    )
    return base.evolve(**changes)


def test_month_inputs_hold_values_with_provenance_and_sources() -> None:
    fact = ObjectRef(type=ObjectType.FACT, id="0192f0c0-0000-7000-8000-000000000002")
    inputs = _inputs(
        rent=InputValue[Money](
            value=money(780), provenance=ProvenanceKind.DOCUMENT, sources=(fact,)
        ),
        assumptions=frozenset({Assumption.WATER_AND_HEATING_FROM_UTILITIES}),
    )
    assert inputs.rent.sources == (fact,)
    assert inputs.persons == 1
    assert sum(c.amount.cents for c in inputs.income) == 141010


@pytest.mark.parametrize(
    "changes",
    [
        {"month": date(2026, 11, 2)},
        {"municipality": given("83")},
        {"adults": given(0)},
        {"children": given(-1)},
        {"rent": given(Money(cents=-1))},
    ],
    ids=["month", "municipality", "adults", "children", "rent"],
)
def test_month_inputs_refuse_impossible_values(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _inputs(**changes)


# Trace and Result.


def _trace() -> Trace:
    step = TraceStep(
        code="housing_allowance.accepted_costs",
        inputs=(
            TraceInput(
                name="rent",
                value=MoneyValue(value=money(780)),
                provenance=ProvenanceKind.USER,
            ),
            TraceInput(
                name="municipality_group",
                value=CodeValue(value="group_2"),
                provenance=ProvenanceKind.CALCULATED,
            ),
            TraceInput(
                name="withholding_rate",
                value=RateValue(value=Decimal("0.1825")),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
        parameters=(rule_parameters(JANUARY_2027).eur("housing_allowance.water_per_person"),),
        rules=(StatuteCitation(statute_id="938/2014", section_key="10", subsection=1),),
        result=MoneyValue(value=money(447)),
    )
    return Trace(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=JANUARY_2027,
        rules_version=RULES_VERSION,
        tables_version=TABLE_VERSION,
        steps=(step,),
        assumptions=(Assumption.PARAMETERS_ASSUMED_UNCHANGED,),
    )


def test_a_trace_round_trips_through_json() -> None:
    trace = _trace()
    stored = trace.to_json()
    assert stored["benefit"] == "housing_allowance"
    assert Trace.model_validate(stored) == trace
    assert trace.step("housing_allowance.accepted_costs").result == MoneyValue(value=money(447))
    with pytest.raises(KeyError):
        trace.step("housing_allowance.unknown")


def test_a_computed_trace_round_trips_through_json_text() -> None:
    # The six-person Oulu household of the case file in 2027: water, heating by region, the cap
    # above four persons, and parameters assumed unchanged (D15).
    inputs = month_inputs(
        month="2027-01",
        municipality="564",
        adults=2,
        children=4,
        rent=1400,
        water_separately=True,
        heating_separately=True,
        gross_income={"wages": 2400},
        others_income={"wages": 2000},
    )
    result = compute_housing_allowance(inputs, rule_parameters(JANUARY_2027), REFERENCE_TABLES)
    trace = result.trace
    assert Assumption.PARAMETERS_ASSUMED_UNCHANGED in trace.assumptions
    stored = json.loads(json.dumps(trace.to_json()))
    assert Trace.model_validate(stored) == trace


def test_a_step_cites_at_least_one_rule() -> None:
    step = _trace().steps[0]
    with pytest.raises(ValidationError):
        step.evolve(rules=())


def test_a_result_has_an_amount_or_a_reason() -> None:
    trace = _trace()
    paid = Result(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=JANUARY_2027,
        amount=money(85.75),
        provenance=ProvenanceKind.ESTIMATED,
        trace=trace,
    )
    assert paid.reason is None
    refused = Result(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=JANUARY_2027,
        amount=None,
        reason=ReasonCode.ALAND_MUNICIPALITY,
        provenance=ProvenanceKind.CALCULATED,
        trace=trace.evolve(steps=(), reason=ReasonCode.ALAND_MUNICIPALITY),
    )
    assert refused.amount is None
    with pytest.raises(ValidationError):
        paid.evolve(reason=ReasonCode.ALAND_MUNICIPALITY)
    with pytest.raises(ValidationError):
        refused.evolve(reason=None)
