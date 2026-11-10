"""Basic toimeentulotuki (1412/1997; task 6.5, ADR-0028, D6, D9, D11, D16): the three Kela
calculator cases of `evals/golden/rules/kela-calculators-2026-11-10.yaml`, read straight from that
file, and the table-driven cases in `cases/toimeentulotuki.yaml`, each to the cent with its trace.

A case's `expected` (or the golden file's `kela`) gives the amount and, where stated, the steps'
results: the adults' and the children's basic amounts, housing costs, the municipality's housing
norm, expenses, net income and income. `assumptions` must be in the trace, `not_assumed` must not;
`refused` names the reason code of a refused case; `assumed_unchanged` marks a month after a
parameter's or a norm table's period (D15). Every trace lists `no_assets` and
`electricity_and_insurance_not_counted`.
"""

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field
from rules_support import given, money, month_inputs, rule_parameters

from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.inputs import Assumption, InputValue, MonthInputs
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.toimeentulotuki import compute
from raindeer.engines.rules.trace import (
    RateValue,
    ReasonCode,
    Result,
    StatuteCitation,
    Trace,
)
from raindeer.evals.documents.paths import REPO_DIR

CASES_FILE = Path(__file__).parent / "cases" / "toimeentulotuki.yaml"
KELA_FILE = REPO_DIR / "evals" / "golden" / "rules" / "kela-calculators-2026-11-10.yaml"
MINIMUM_CASES = 15

STEP_OF = {
    "basic_amount_adults": "toimeentulotuki.basic_amount_adults",
    "basic_amount_children": "toimeentulotuki.basic_amount_children",
    "housing_costs": "toimeentulotuki.housing_costs",
    "housing_norm": "toimeentulotuki.housing_norm",
    "expenses": "toimeentulotuki.expenses",
    "net_income": "toimeentulotuki.net_income",
    "income": "toimeentulotuki.income",
}

# The sections every computed trace cites (the task's criterion), with § 6 for the amount.
CITED_SECTIONS = {"6", "7", "7a", "9", "11"}
# Decree 144/2024's annex for each year's housing norms; Kela's guideline for the basic amount.
DECREE_SNAPSHOTS = {
    2026: "finlex/2024-144/fin@20250965.xml.gz",
    2027: "finlex/2024-144/fin@20260765.xml.gz",
}
KNOWN_SNAPSHOTS = {"kela/toimeentulotuki-ohje.txt", *DECREE_SNAPSHOTS.values()}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Euros = Annotated[Decimal, Field(decimal_places=2)]


class Expected(_Strict):
    amount: Euros | None = None
    refused: ReasonCode | None = None
    basic_amount_adults: Euros | None = None
    basic_amount_children: Euros | None = None
    housing_costs: Euros | None = None
    housing_norm: Euros | None = None
    expenses: Euros | None = None
    net_income: Euros | None = None
    income: Euros | None = None
    assumptions: frozenset[Assumption] = frozenset()
    not_assumed: frozenset[Assumption] = frozenset()
    assumed_unchanged: bool = False


class Case(_Strict):
    id: str
    derivation: str | None = None
    month: str
    municipality: str
    adults: int
    children: int
    gross_income: Mapping[str, Euros] = Field(default_factory=dict)
    others_income: Mapping[str, Euros] = Field(default_factory=dict)
    withholding_rate: Decimal | None = None
    housing_allowance: Euros | None = None
    rent: Euros
    utilities: Euros = Decimal(0)
    health_expense: Euros | None = None
    expected: Expected

    def inputs(self) -> MonthInputs:
        inputs = month_inputs(
            month=self.month,
            municipality=self.municipality,
            adults=self.adults,
            children=self.children,
            rent=self.rent,
            water_separately=self.utilities > 0,
            heating_separately=False,
            gross_income=self.gross_income,
            others_income=self.others_income,
        )
        return inputs.evolve(
            utilities=given(money(self.utilities)),
            health_expense=(
                None if self.health_expense is None else given(money(self.health_expense))
            ),
            withholding_rate=(
                None
                if self.withholding_rate is None
                else InputValue[Decimal](
                    value=self.withholding_rate, provenance=ProvenanceKind.DOCUMENT
                )
            ),
        )

    def compute(self) -> Result:
        inputs = self.inputs()
        allowance = (
            None
            if self.housing_allowance is None
            else InputValue[Money](
                value=money(self.housing_allowance), provenance=ProvenanceKind.CALCULATED
            )
        )
        return compute(
            inputs,
            rule_parameters(inputs.month),
            REFERENCE_TABLES,
            housing_allowance=allowance,
        )


class KelaCase(_Strict):
    """The golden file's form: net income as entered, water as the only utility."""

    id: str
    month: str
    municipality: str
    family: Mapping[str, int]
    net_income: Euros
    rent: Euros
    water: Euros
    health_costs: Euros
    kela: Mapping[str, object]

    def case(self) -> Case:
        # Children's ages are unknown to the engine (D16): only children under 10 here.
        assert self.family["children_10_17"] == 0
        basic = self.kela["basic_amounts"]
        assert isinstance(basic, dict)
        children = sum(Decimal(str(v)) for k, v in basic.items() if k.startswith("child_"))
        adults = sum(Decimal(str(v)) for k, v in basic.items() if not k.startswith("child_"))
        norm = self.kela.get("housing_norm")
        return Case(
            id=self.id,
            month=self.month,
            municipality=self.municipality,
            adults=self.family["adults"],
            children=self.family["children_under_10"],
            # Already net: entered as social benefits or earned income, no payslip rate.
            gross_income={"other": self.net_income},
            rent=self.rent,
            utilities=self.water,
            health_expense=self.health_costs or None,
            expected=Expected(
                amount=Decimal(str(self.kela["amount"])),
                expenses=Decimal(str(self.kela["expenses"])),
                basic_amount_adults=adults,
                basic_amount_children=children if children else None,
                housing_norm=None if norm is None else Decimal(str(norm)),
                assumptions=frozenset({Assumption.RENT_ABOVE_NORM}) if norm else frozenset(),
                not_assumed=frozenset() if norm else frozenset({Assumption.RENT_ABOVE_NORM}),
            ),
        )


def _kela_cases() -> list[Case]:
    data = yaml.safe_load(KELA_FILE.read_text(encoding="utf-8"))
    assert data["test"] is True
    return [KelaCase.model_validate(raw).case() for raw in data["toimeentulotuki"]]


def _table_cases() -> list[Case]:
    raw = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    return [Case.model_validate(case) for case in raw]


KELA_CASES = _kela_cases()
TABLE_CASES = _table_cases()
ALL_CASES = KELA_CASES + TABLE_CASES
COMPUTED = [c for c in ALL_CASES if c.expected.refused is None]


def _step_money(trace: Trace, code: str) -> Money:
    result = trace.step(code).result
    assert isinstance(result, MoneyValue), code
    return result.value


def _case(case_id: str) -> Case:
    (case,) = (c for c in ALL_CASES if c.id == case_id)
    return case


def test_the_case_sets_are_complete() -> None:
    assert len(KELA_CASES) == 3
    assert all(case.derivation for case in TABLE_CASES)
    assert len(ALL_CASES) >= MINIMUM_CASES
    ids = [case.id for case in ALL_CASES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", KELA_CASES, ids=lambda c: c.id)
def test_kela_calculator_cases_to_the_cent(case: Case) -> None:
    result = case.compute()
    kela = case.expected
    assert kela.amount is not None and kela.expenses is not None
    assert result.amount == money(kela.amount)
    assert _step_money(result.trace, STEP_OF["expenses"]) == money(kela.expenses)
    assert kela.basic_amount_adults is not None
    adults = _step_money(result.trace, STEP_OF["basic_amount_adults"])
    assert adults == money(kela.basic_amount_adults)


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda c: c.id)
def test_case(case: Case) -> None:
    result = case.compute()
    expected = case.expected
    assert result.benefit is BenefitCode.TOIMEENTULOTUKI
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
    assert _step_money(result.trace, "toimeentulotuki.amount") == money(expected.amount)
    for field, code in STEP_OF.items():
        value = getattr(expected, field)
        if value is not None:
            assert _step_money(result.trace, code) == money(value), field
    codes = [step.code for step in result.trace.steps]
    assert ("toimeentulotuki.basic_amount_children" in codes) is (case.children > 0)
    assert ("toimeentulotuki.health_expense" in codes) is bool(case.health_expense)
    assumptions = set(result.trace.assumptions)
    assert expected.assumptions <= assumptions
    assert not expected.not_assumed & assumptions
    unchanged = Assumption.PARAMETERS_ASSUMED_UNCHANGED in assumptions
    assert unchanged is expected.assumed_unchanged
    assert result.provenance is (
        ProvenanceKind.ESTIMATED if expected.assumed_unchanged else ProvenanceKind.CALCULATED
    )


def test_the_steps_and_their_order() -> None:
    trace = _case("health-expense-of-the-month").compute().trace
    assert [step.code for step in trace.steps] == [
        "toimeentulotuki.basic_amount_adults",
        "toimeentulotuki.housing_norm",
        "toimeentulotuki.housing_costs",
        "toimeentulotuki.health_expense",
        "toimeentulotuki.expenses",
        "toimeentulotuki.net_income",
        "toimeentulotuki.income",
        "toimeentulotuki.amount",
    ]
    family = _case("couple-three-children").compute().trace
    assert [p.name for p in family.step("toimeentulotuki.basic_amount_adults").parameters] == [
        "toimeentulotuki.basic_amount_single",
        "toimeentulotuki.other_adult_share",
    ]
    assert [p.name for p in family.step("toimeentulotuki.basic_amount_children").parameters] == [
        "toimeentulotuki.basic_amount_single",
        "toimeentulotuki.child_under_10_share",
        "toimeentulotuki.second_child_reduction",
        "toimeentulotuki.third_child_reduction",
    ]
    parent = _case("single-parent-one-child").compute().trace
    assert [p.name for p in parent.step("toimeentulotuki.basic_amount_adults").parameters] == [
        "toimeentulotuki.basic_amount_single",
        "toimeentulotuki.single_parent_increase",
    ]
    assert [p.name for p in parent.step("toimeentulotuki.basic_amount_children").parameters] == [
        "toimeentulotuki.basic_amount_single",
        "toimeentulotuki.child_under_10_share",
    ]


@pytest.mark.parametrize("case", COMPUTED, ids=lambda c: c.id)
def test_each_step_cites_its_rule(case: Case) -> None:
    trace = case.compute().trace
    sections: set[str] = set()
    for step in trace.steps:
        assert step.rules, step.code
        for rule in step.rules:
            if isinstance(rule, StatuteCitation):
                assert rule.statute_id == "1412/1997", step.code
                sections.add(rule.section_key)
            else:
                assert isinstance(rule, ExternalParameterSource)
                assert rule.snapshot in KNOWN_SNAPSHOTS, rule.snapshot
    assert sections >= CITED_SECTIONS
    # The norm comes from the decree under § 7 a 2 mom; rent above it is § 7 a 4 mom's note.
    norm_rules = trace.step("toimeentulotuki.housing_norm").rules
    assert StatuteCitation(statute_id="1412/1997", section_key="7a", subsection=2) in norm_rules
    (decree,) = (r for r in norm_rules if isinstance(r, ExternalParameterSource))
    year = int(case.month[:4])
    assert decree.snapshot == DECREE_SNAPSHOTS[min(year, 2027)]
    housing_rules = trace.step("toimeentulotuki.housing_costs").rules
    above = Assumption.RENT_ABOVE_NORM in trace.assumptions
    note = StatuteCitation(statute_id="1412/1997", section_key="7a", subsection=4)
    assert (note in housing_rules) is above


def test_assumptions_always_listed_and_passed_through() -> None:
    case = _case("single-wages-payslip-rate")
    inputs = case.inputs().evolve(
        assumptions=frozenset(
            {
                Assumption.WATER_AND_HEATING_FROM_UTILITIES,
                Assumption.INCOME_CARRIED_FORWARD,
                Assumption.OTHER_INCOME_IS_YLEISTUKI,
                Assumption.NOT_LIVING_WITH_PARENTS,
                Assumption.ELECTRICITY_PAID_SEPARATELY,
            }
        )
    )
    trace = compute(inputs, rule_parameters(inputs.month), REFERENCE_TABLES).trace
    assert set(trace.assumptions) == {
        Assumption.NO_ASSETS,
        Assumption.ELECTRICITY_AND_INSURANCE_NOT_COUNTED,
        Assumption.NET_FROM_PAYSLIP_RATE,
        Assumption.WATER_AND_HEATING_FROM_UTILITIES,
        Assumption.INCOME_CARRIED_FORWARD,
        Assumption.OTHER_INCOME_IS_YLEISTUKI,
    }
    assert list(trace.assumptions) == sorted(trace.assumptions)


def test_no_income_needs_no_net_income_assumption() -> None:
    trace = _case("single-no-income-helsinki").compute().trace
    assert trace.assumptions == (
        Assumption.ELECTRICITY_AND_INSURANCE_NOT_COUNTED,
        Assumption.NO_ASSETS,
    )


def test_the_income_steps_show_the_components_rate_and_housing_allowance() -> None:
    trace = _case("housing-allowance-counted").compute().trace
    net = trace.step("toimeentulotuki.net_income")
    assert [i.name for i in net.inputs] == [
        "income.applicant.wages",
        "income.applicant.yleistuki",
        "withholding_rate",
    ]
    assert net.inputs[-1].value == RateValue(value=Decimal("0.18"))
    assert net.inputs[-1].provenance is ProvenanceKind.DOCUMENT
    income = trace.step("toimeentulotuki.income")
    assert [i.name for i in income.inputs] == ["net_income", "housing_allowance"]
    assert income.inputs[1].provenance is ProvenanceKind.CALCULATED


def test_a_computed_trace_round_trips_through_json() -> None:
    trace = _case("couple-three-children").compute().trace
    assert Trace.model_validate(trace.to_json()) == trace


def test_every_trace_says_electricity_and_insurance_arent_counted() -> None:
    for case in COMPUTED:
        assumptions = case.compute().trace.assumptions
        assert Assumption.ELECTRICITY_AND_INSURANCE_NOT_COUNTED in assumptions, case.id
        assert Assumption.NO_ASSETS in assumptions, case.id


def test_one_family_when_two_adults_or_other_members_income() -> None:
    for case in COMPUTED:
        one_family = Assumption.HOUSEHOLD_IS_ONE_FAMILY in case.compute().trace.assumptions
        assert one_family is (case.adults >= 2 or bool(case.others_income)), case.id
