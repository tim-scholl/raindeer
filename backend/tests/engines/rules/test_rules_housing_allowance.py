"""General housing allowance (938/2014; task 6.4, ADR-0028): the five Kela calculator cases of
`evals/golden/rules/kela-calculators-2026-11-10.yaml`, read straight from that file, and the
table-driven cases in `cases/housing_allowance.yaml`, each to the cent with its trace.

A case's `expected` (or the golden file's `kela`) gives the amount and, where stated, the steps'
results: accepted costs (capped), the basic deductible, the household income, the flat water and
heating amounts and the support before the 15 EUR minimum. `refused` names the reason code of a
refused case. `assumed_unchanged` marks a month after the 2026 amounts' period (D15).
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field
from rules_support import money, month_inputs, rule_parameters

from raindeer.domain.corpus import ParameterSourceKind
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.housing_allowance import compute
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES, MissingParameterError, RuleParameters
from raindeer.engines.rules.trace import ReasonCode, Result, StatuteCitation, Trace
from raindeer.evals.documents.paths import REPO_DIR

CASES_FILE = Path(__file__).parent / "cases" / "housing_allowance.yaml"
KELA_FILE = REPO_DIR / "evals" / "golden" / "rules" / "kela-calculators-2026-11-10.yaml"
MINIMUM_CASES = 20

STEP_OF = {
    "accepted_costs": "housing_allowance.accepted_costs",
    "basic_deductible": "housing_allowance.basic_deductible",
    "household_income": "housing_allowance.income",
    "water": "housing_allowance.water",
    "heating": "housing_allowance.heating",
    "support": "housing_allowance.support",
}

# The sections every computed trace cites (the task's criterion).
CITED_SECTIONS = {"8", "9", "10", "12", "16", "24", "52"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Euros = Annotated[Decimal, Field(decimal_places=2)]


class Expected(_Strict):
    amount: Euros | None = None
    refused: ReasonCode | None = None
    accepted_costs: Euros | None = None
    basic_deductible: Euros | None = None
    household_income: Euros | None = None
    water: Euros | None = None
    heating: Euros | None = None
    support: Euros | None = None
    assumed_unchanged: bool = False


class Case(_Strict):
    id: str
    derivation: str | None = None
    month: str
    municipality: str
    adults: int
    children: int
    gross_income: Mapping[str, Decimal] = Field(default_factory=dict)
    others_income: Mapping[str, Decimal] = Field(default_factory=dict)
    rent: Decimal
    water_separately: bool
    heating_separately: bool
    # The golden file's key is `kela`; the case file's `expected`.
    kela: Expected | None = None
    expected: Expected | None = None

    @property
    def outcome(self) -> Expected:
        found = self.kela or self.expected
        assert found is not None, f"{self.id}: no expected result"
        return found

    def compute(self) -> Result:
        inputs = month_inputs(
            month=self.month,
            municipality=self.municipality,
            adults=self.adults,
            children=self.children,
            rent=self.rent,
            water_separately=self.water_separately,
            heating_separately=self.heating_separately,
            gross_income=self.gross_income,
            others_income=self.others_income,
        )
        return compute(inputs, rule_parameters(inputs.month), REFERENCE_TABLES)


def _kela_cases() -> list[Case]:
    data = yaml.safe_load(KELA_FILE.read_text(encoding="utf-8"))
    assert data["test"] is True
    return [Case.model_validate(raw) for raw in data["housing_allowance"]]


def _table_cases() -> list[Case]:
    raw = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    return [Case.model_validate(case) for case in raw]


KELA_CASES = _kela_cases()
TABLE_CASES = _table_cases()
ALL_CASES = KELA_CASES + TABLE_CASES


def _step_money(trace: Trace, code: str) -> Money:
    result = trace.step(code).result
    assert isinstance(result, MoneyValue), code
    return result.value


def test_the_case_sets_are_complete() -> None:
    assert len(KELA_CASES) == 5
    assert all(case.kela is not None and case.derivation is None for case in KELA_CASES)
    assert len(TABLE_CASES) >= MINIMUM_CASES
    assert all(case.expected is not None and case.derivation for case in TABLE_CASES)
    ids = [case.id for case in ALL_CASES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", KELA_CASES, ids=lambda c: c.id)
def test_kela_calculator_cases_to_the_cent(case: Case) -> None:
    result = case.compute()
    kela = case.outcome
    assert kela.amount is not None
    assert kela.accepted_costs is not None and kela.basic_deductible is not None
    assert result.amount == money(kela.amount)
    assert _step_money(result.trace, STEP_OF["accepted_costs"]) == money(kela.accepted_costs)
    assert _step_money(result.trace, STEP_OF["basic_deductible"]) == money(kela.basic_deductible)


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda c: c.id)
def test_case(case: Case) -> None:
    result = case.compute()
    expected = case.outcome
    assert result.benefit is BenefitCode.HOUSING_ALLOWANCE
    assert result.trace.rules_version == RULES_VERSION
    if expected.refused is not None:
        assert result.amount is None
        assert result.reason is expected.refused
        assert result.trace.reason is expected.refused
        assert result.trace.steps == ()
        return
    assert expected.amount is not None
    assert result.reason is None
    assert result.amount == money(expected.amount)
    assert _step_money(result.trace, "housing_allowance.payable") == money(expected.amount)
    for field, code in STEP_OF.items():
        value = getattr(expected, field)
        if value is not None:
            assert _step_money(result.trace, code) == money(value), field
    codes = [step.code for step in result.trace.steps]
    assert ("housing_allowance.water" in codes) is case.water_separately
    assert ("housing_allowance.heating" in codes) is case.heating_separately
    unchanged = Assumption.PARAMETERS_ASSUMED_UNCHANGED in result.trace.assumptions
    assert unchanged is expected.assumed_unchanged
    assert result.provenance is (
        ProvenanceKind.ESTIMATED if expected.assumed_unchanged else ProvenanceKind.CALCULATED
    )


@pytest.mark.parametrize(
    "case", [c for c in ALL_CASES if c.outcome.refused is None], ids=lambda c: c.id
)
def test_each_step_cites_its_rule_and_the_parameters_used(case: Case) -> None:
    trace = case.compute().trace
    cited: set[str] = set()
    for step in trace.steps:
        assert step.rules, step.code
        for rule in step.rules:
            assert isinstance(rule, StatuteCitation), step.code
            assert rule.statute_id == "938/2014"
            cited.add(rule.section_key)
    assert cited >= CITED_SECTIONS
    used = {p.name for step in trace.steps for p in step.parameters}
    assert {
        "housing_allowance.support_rate",
        "housing_allowance.deductible_rate",
        "housing_allowance.deductible_minimum",
        "housing_allowance.minimum_payable",
        "housing_allowance.full_support_income_base",
        "housing_allowance.full_support_income_per_adult",
        "housing_allowance.full_support_income_per_child",
    } <= used
    assert any(name.startswith("housing_allowance.max_costs.") for name in used)
    for step in trace.steps:
        for parameter in step.parameters:
            assert parameter.source.kind in set(ParameterSourceKind)
            assert parameter.assumed_unchanged is (
                case.outcome.assumed_unchanged and parameter.valid_to is not None
            )
    # The inputs keep their provenance; every derived input is `calculated`.
    provenances = {i.provenance for step in trace.steps for i in step.inputs}
    assert provenances <= {ProvenanceKind.USER, ProvenanceKind.CALCULATED}


def test_the_steps_and_their_order() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "ha-4-turku-couple-three-children-heating")
    trace = case.compute().trace
    assert [step.code for step in trace.steps] == [
        "housing_allowance.household",
        "housing_allowance.municipality_group",
        "housing_allowance.water",
        "housing_allowance.heating",
        "housing_allowance.housing_costs",
        "housing_allowance.max_costs",
        "housing_allowance.accepted_costs",
        "housing_allowance.income",
        "housing_allowance.full_support_income",
        "housing_allowance.basic_deductible",
        "housing_allowance.support",
        "housing_allowance.payable",
    ]
    max_costs = trace.step("housing_allowance.max_costs")
    assert [p.name for p in max_costs.parameters] == [
        "housing_allowance.max_costs.group_2.persons_4",
        "housing_allowance.max_costs.group_2.additional_person",
    ]
    heating = trace.step("housing_allowance.heating")
    assert [p.name for p in heating.parameters] == [
        "housing_allowance.heating_first_person",
        "housing_allowance.heating_additional_person",
    ]
    assert _step_money(trace, "housing_allowance.housing_costs") == money(1510)
    assert _step_money(trace, "housing_allowance.full_support_income") == money(1743)


def test_heating_parameters_follow_the_region() -> None:
    (east,) = (c for c in TABLE_CASES if c.id == "heating-east-three-persons")
    (north,) = (c for c in TABLE_CASES if c.id == "heating-north-one-person")
    assert [p.name for p in east.compute().trace.step("housing_allowance.heating").parameters] == [
        "housing_allowance.heating_first_person_east",
        "housing_allowance.heating_additional_person_east",
    ]
    assert [p.name for p in north.compute().trace.step("housing_allowance.heating").parameters] == [
        "housing_allowance.heating_first_person_north",
        "housing_allowance.heating_additional_person_north",
    ]


def test_the_housing_allowance_assumptions_are_listed() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "ha-1-tampere-single-part-time")
    assumptions = set(case.compute().trace.assumptions)
    assert assumptions == {
        Assumption.ELECTRICITY_PAID_SEPARATELY,
        Assumption.NO_SUBTENANT,
        Assumption.NO_DISABLED_MEMBER,
        Assumption.NO_ASSETS,
    }


def test_mapping_assumptions_for_housing_allowance_are_kept_and_others_dropped() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "ha-1-tampere-single-part-time")
    inputs = month_inputs(
        month=case.month,
        municipality=case.municipality,
        adults=1,
        children=0,
        rent=case.rent,
        water_separately=True,
        heating_separately=False,
        gross_income=case.gross_income,
    ).evolve(
        assumptions=frozenset(
            {
                Assumption.WATER_AND_HEATING_FROM_UTILITIES,
                Assumption.INCOME_CARRIED_FORWARD,
                Assumption.OTHER_INCOME_IS_YLEISTUKI,
                Assumption.CHILDREN_UNDER_10,
                Assumption.GROSS_AS_NET,
            }
        )
    )
    trace = compute(inputs, rule_parameters(inputs.month), REFERENCE_TABLES).trace
    assert Assumption.WATER_AND_HEATING_FROM_UTILITIES in trace.assumptions
    assert Assumption.INCOME_CARRIED_FORWARD in trace.assumptions
    assert Assumption.OTHER_INCOME_IS_YLEISTUKI in trace.assumptions
    assert Assumption.CHILDREN_UNDER_10 not in trace.assumptions
    assert Assumption.GROSS_AS_NET not in trace.assumptions
    assert list(trace.assumptions) == sorted(trace.assumptions)


def test_the_income_step_lists_each_component() -> None:
    (case,) = (c for c in TABLE_CASES if c.id == "four-persons-group-3")
    income = case.compute().trace.step("housing_allowance.income")
    assert [i.name for i in income.inputs] == [
        "income.applicant.wages",
        "income.applicant.yleistuki",
        "income.other_members.other",
    ]


def test_a_missing_parameter_is_an_error_naming_it() -> None:
    (case,) = KELA_CASES[:1]
    inputs = month_inputs(
        month=case.month,
        municipality=case.municipality,
        adults=1,
        children=0,
        rent=case.rent,
        water_separately=True,
        heating_separately=False,
    )
    with pytest.raises(MissingParameterError, match=r"housing_allowance\."):
        compute(inputs, RuleParameters.for_month(date(2026, 11, 1), ()), REFERENCE_TABLES)
