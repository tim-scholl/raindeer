"""Yleistuki (48/2026 with 1290/2002; task 6.5, ADR-0028): the six Kela calculator cases of
`evals/golden/rules/kela-calculators-2026-11-10.yaml`, read straight from that file, and the
table-driven cases in `cases/yleistuki.yaml`, each to the cent with its trace.

A case's `expected` (or the golden file's `kela`) gives the daily and the monthly amount and,
where stated, the daily earnings adjustment and the monthly means test reduction (48/2026 § 17,
the D17 amendment). `refused` names the reason code of a refused case; `assumed_unchanged` marks
a month after the full amount's period (D15).
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field
from rules_support import money, month_inputs, rule_parameters

from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES, MissingParameterError
from raindeer.engines.rules.trace import ReasonCode, Result, StatuteCitation, Trace
from raindeer.engines.rules.yleistuki import compute
from raindeer.evals.documents.paths import REPO_DIR

CASES_FILE = Path(__file__).parent / "cases" / "yleistuki.yaml"
KELA_FILE = REPO_DIR / "evals" / "golden" / "rules" / "kela-calculators-2026-11-10.yaml"
MINIMUM_CASES = 15
TAMPERE = "837"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Euros = Annotated[Decimal, Field(decimal_places=2)]


class Expected(_Strict):
    daily: Euros | None = None
    monthly: Euros | None = None
    earnings_adjustment: Euros | None = None
    means_test: Euros | None = None
    refused: ReasonCode | None = None
    assumed_unchanged: bool = False


class Case(_Strict):
    """The applicant's gross wages, other income and recorded yleistuki payment; the other
    household members' wages and other income. Household and rent don't matter to yleistuki."""

    id: str
    derivation: str | None = None
    month: str
    municipality: str = TAMPERE
    wages: Euros = Decimal(0)
    other_income: Euros = Decimal(0)
    yleistuki: Euros = Decimal(0)
    others_wages: Euros = Decimal(0)
    others_other_income: Euros = Decimal(0)
    expected: Expected

    def compute(self) -> Result:
        applicant = {
            kind: amount
            for kind, amount in (
                ("wages", self.wages),
                ("other", self.other_income),
                ("yleistuki", self.yleistuki),
            )
            if amount
        }
        others = {
            kind: amount
            for kind, amount in (("wages", self.others_wages), ("other", self.others_other_income))
            if amount
        }
        inputs = month_inputs(
            month=self.month,
            municipality=self.municipality,
            adults=2 if others else 1,
            children=0,
            rent=Decimal(500),
            water_separately=True,
            heating_separately=False,
            gross_income=applicant,
            others_income=others,
        )
        return compute(inputs, rule_parameters(inputs.month), REFERENCE_TABLES)


def _kela_cases() -> list[Case]:
    data = yaml.safe_load(KELA_FILE.read_text(encoding="utf-8"))
    assert data["test"] is True
    return [
        Case(
            id=raw["id"],
            month=raw["month"],
            wages=Decimal(str(raw["wages_monthly"])),
            other_income=Decimal(str(raw["other_income_monthly"])),
            expected=Expected.model_validate(raw["kela"]),
        )
        for raw in data["yleistuki"]
    ]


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


def test_the_case_sets_are_complete() -> None:
    assert len(KELA_CASES) == 6
    assert all(case.derivation for case in TABLE_CASES)
    assert len(ALL_CASES) >= MINIMUM_CASES
    ids = [case.id for case in ALL_CASES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", KELA_CASES, ids=lambda c: c.id)
def test_kela_calculator_cases_to_the_cent(case: Case) -> None:
    result = case.compute()
    kela = case.expected
    assert kela.daily is not None and kela.monthly is not None
    assert _step_money(result.trace, "yleistuki.daily") == money(kela.daily)
    assert result.amount == money(kela.monthly)


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda c: c.id)
def test_case(case: Case) -> None:
    result = case.compute()
    expected = case.expected
    assert result.benefit is BenefitCode.YLEISTUKI
    assert result.trace.rules_version == RULES_VERSION
    if expected.refused is not None:
        assert result.amount is None
        assert result.reason is expected.refused
        assert result.trace.reason is expected.refused
        assert result.trace.steps == ()
        return
    assert expected.daily is not None and expected.monthly is not None
    assert result.reason is None
    assert result.amount == money(expected.monthly)
    assert _step_money(result.trace, "yleistuki.monthly") == money(expected.monthly)
    assert _step_money(result.trace, "yleistuki.daily") == money(expected.daily)
    if expected.earnings_adjustment is not None:
        adjustment = _step_money(result.trace, "yleistuki.earnings_adjustment")
        assert adjustment == money(expected.earnings_adjustment)
    if expected.means_test is not None:
        reduction = _step_money(result.trace, "yleistuki.means_test")
        assert reduction == money(expected.means_test)
    unchanged = Assumption.PARAMETERS_ASSUMED_UNCHANGED in result.trace.assumptions
    assert unchanged is expected.assumed_unchanged
    assert result.provenance is (
        ProvenanceKind.ESTIMATED if expected.assumed_unchanged else ProvenanceKind.CALCULATED
    )


def test_the_steps_and_their_order() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "yt-2-part-time-wages")
    trace = case.compute().trace
    assert [step.code for step in trace.steps] == [
        "yleistuki.full_amount",
        "yleistuki.earnings_adjustment",
        "yleistuki.means_test",
        "yleistuki.daily",
        "yleistuki.monthly",
    ]
    assert _step_money(trace, "yleistuki.full_amount") == money("37.21")
    assert [p.name for p in trace.step("yleistuki.full_amount").parameters] == [
        "yleistuki.full_daily"
    ]
    assert [p.name for p in trace.step("yleistuki.earnings_adjustment").parameters] == [
        "yleistuki.earned_income_rate",
        "yleistuki.days_per_month",
    ]
    assert [p.name for p in trace.step("yleistuki.monthly").parameters] == [
        "yleistuki.days_per_month"
    ]
    assert [p.name for p in trace.step("yleistuki.means_test").parameters] == [
        "yleistuki.means_test_limit",
        "yleistuki.means_test_rate",
    ]
    assert _step_money(trace, "yleistuki.means_test") == Money.zero()
    daily = trace.step("yleistuki.daily")
    assert [i.name for i in daily.inputs] == ["full_amount", "earnings_adjustment", "means_test"]
    assert [p.name for p in daily.parameters] == ["yleistuki.days_per_month"]


def test_both_reductions_are_rounded_once() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "yt-5-wages-and-other-income")
    trace = case.compute().trace
    # 600 / 43 = 13,9535 -> 13,95 shown; 0,5 x (500 - 311) = 94,50 a month;
    # 37,21 - 13,9535 - 94,50 / 21,5 = 18,8612 -> 18,86 (Kela); x 21,5 = 405,49.
    assert _step_money(trace, "yleistuki.earnings_adjustment") == money("13.95")
    assert _step_money(trace, "yleistuki.means_test") == money("94.50")
    assert _step_money(trace, "yleistuki.daily") == money("18.86")
    assert _step_money(trace, "yleistuki.monthly") == money("405.49")


@pytest.mark.parametrize("case", COMPUTED, ids=lambda c: c.id)
def test_each_step_cites_its_rule(case: Case) -> None:
    trace = case.compute().trace
    sections: set[str] = set()
    snapshots: set[str] = set()
    for step in trace.steps:
        assert step.rules, step.code
        for rule in step.rules:
            if isinstance(rule, StatuteCitation):
                assert rule.statute_id == "48/2026", step.code
                sections.add(rule.section_key)
            else:
                assert isinstance(rule, ExternalParameterSource)
                snapshots.add(rule.snapshot)
    assert sections == {"15", "16", "17"}
    # 1290/2002 (outside the corpus) and Kela's page, as their committed snapshots.
    assert snapshots == {"finlex/2002-1290/fin@20260629.xml.gz", "kela/yleistuki.txt"}
    assert trace.step("yleistuki.means_test").rules == (
        StatuteCitation(statute_id="48/2026", section_key="16", subsection=1),
        StatuteCitation(statute_id="48/2026", section_key="17", subsection=1),
    )


def test_the_wages_step_lists_only_the_applicants_wages() -> None:
    (case,) = (c for c in TABLE_CASES if c.id == "other-members-wages-ignored")
    step = case.compute().trace.step("yleistuki.earnings_adjustment")
    assert [i.name for i in step.inputs] == ["income.applicant.wages"]
    (wages,) = step.inputs
    assert wages.provenance is ProvenanceKind.USER


def test_other_income_is_shown_in_the_means_test_step() -> None:
    (case,) = (c for c in TABLE_CASES if c.id == "other-income-500")
    step = case.compute().trace.step("yleistuki.means_test")
    assert [i.name for i in step.inputs] == ["income.applicant.other"]


def test_the_other_members_income_and_the_payment_arent_means_tested() -> None:
    for case_id in ("other-members-other-income-ignored", "the-payment-itself-ignored"):
        (case,) = (c for c in TABLE_CASES if c.id == case_id)
        assert case.compute().trace.step("yleistuki.means_test").inputs == ()


def test_the_yleistuki_assumptions_are_listed() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "yt-2-part-time-wages")
    inputs = month_inputs(
        month=case.month,
        municipality=TAMPERE,
        adults=1,
        children=0,
        rent=500,
        water_separately=True,
        heating_separately=False,
        gross_income={"wages": 812.50},
    )
    params = rule_parameters(inputs.month)
    plain = compute(inputs, params, REFERENCE_TABLES).trace
    assert plain.assumptions == (
        Assumption.MEANS_TEST_INCOME_AS_RECORDED,
        Assumption.NOT_LIVING_WITH_PARENTS,
    )
    mapped = inputs.evolve(
        assumptions=frozenset(
            {
                Assumption.INCOME_CARRIED_FORWARD,
                Assumption.OTHER_INCOME_IS_YLEISTUKI,
                Assumption.WATER_AND_HEATING_FROM_UTILITIES,
                Assumption.CHILDREN_UNDER_10,
            }
        )
    )
    trace = compute(mapped, params, REFERENCE_TABLES).trace
    assert set(trace.assumptions) == {
        Assumption.MEANS_TEST_INCOME_AS_RECORDED,
        Assumption.NOT_LIVING_WITH_PARENTS,
        Assumption.INCOME_CARRIED_FORWARD,
        Assumption.OTHER_INCOME_IS_YLEISTUKI,
    }


def test_a_computed_trace_round_trips_through_json() -> None:
    (case,) = (c for c in KELA_CASES if c.id == "yt-4-wages-rounding")
    trace = case.compute().trace
    assert Trace.model_validate(trace.to_json()) == trace


def test_before_yleistuki_existed_the_parameters_are_missing() -> None:
    inputs = month_inputs(
        month="2026-04",
        municipality=TAMPERE,
        adults=1,
        children=0,
        rent=500,
        water_separately=True,
        heating_separately=False,
    )
    with pytest.raises(MissingParameterError, match=r"yleistuki\."):
        compute(inputs, rule_parameters(date(2026, 4, 1)), REFERENCE_TABLES)


def test_several_wage_components_are_added() -> None:
    inputs = month_inputs(
        month="2026-11",
        municipality=TAMPERE,
        adults=1,
        children=0,
        rent=500,
        water_separately=True,
        heating_separately=False,
        gross_income={"wages": 400.00},
    )
    (wages,) = inputs.income
    split = inputs.evolve(income=(wages, wages.evolve(amount=money("412.50"))))
    result = compute(split, rule_parameters(split.month), REFERENCE_TABLES)
    # 400 + 412,50 = 812,50: as yt-2.
    assert result.amount == money("393.67")
