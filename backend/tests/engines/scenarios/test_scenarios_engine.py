"""The scenario engine (task 6.10, ADR-0029): six months from the current month, baseline and
scenario per benefit as the rules compute them, the wages, totals before tax (D22), the
what-changes items that apply, a trace per benefit for the first month that changes, and the
amount a decision pays next to the baseline.

The month-by-month amounts are in `cases/scenarios.yaml`, each with its derivation; every golden
case of the four specs is there. TEST values, synthetic households.
"""

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from scenario_support import (
    NOVEMBER,
    SPECS,
    aleksi_like,
    baseline,
    baseline_of,
    cents,
    full_time_worker,
    run_on,
)

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.refs import ObjectType
from raindeer.domain.scenarios import ScenarioInputError, add_months
from raindeer.domain.values import CodeValue, Money, MoneyValue
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.trace import ReasonCode
from raindeer.engines.scenarios import Baseline, ScenarioResult

CASES_FILE = Path(__file__).parent / "cases" / "scenarios.yaml"
CASES: dict[str, Any] = yaml.safe_load(CASES_FILE.read_text())
BENEFITS = (BenefitCode.YLEISTUKI, BenefitCode.HOUSING_ALLOWANCE, BenefitCode.TOIMEENTULOTUKI)
SIX_MONTHS = tuple(add_months(NOVEMBER, i) for i in range(6))

HA = BenefitCode.HOUSING_ALLOWANCE
YT = BenefitCode.YLEISTUKI
TT = BenefitCode.TOIMEENTULOTUKI


def _money(value: float | str) -> Money:
    return cents(f"{value:.2f}" if isinstance(value, float) else str(value))


def _row(values: Mapping[str, Any]) -> dict[str, Money]:
    return {name: _money(float(amount)) for name, amount in values.items()}


def _inputs(case: Mapping[str, Any]) -> Mapping[str, object]:
    if "golden" in case:
        spec = SPECS[ScenarioType(case["type"])]
        (golden,) = [g for g in spec.golden_cases if g.name == case["golden"]]
        assert golden.current_month == NOVEMBER
        return golden.inputs
    inputs: Mapping[str, object] = case["inputs"]
    return inputs


def _run(case: Mapping[str, Any]) -> ScenarioResult:
    kind = ScenarioType(case["type"])
    return run_on(kind, _inputs(case), baseline(case["baseline"]))


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["id"])
def test_each_case_gives_its_month_by_month_amounts(case: Mapping[str, Any]) -> None:
    result = _run(case)
    base = _row(CASES["baselines"][case["baseline"]]["month"])
    scenario_months = {
        date.fromisoformat(f"{month}-01"): _row(values)
        for month, values in case["scenario"].items()
    }
    assert set(scenario_months) <= set(SIX_MONTHS)
    assert tuple(m.month for m in result.months) == SIX_MONTHS

    expected_total_difference = Money.zero()
    for month in result.months:
        want = scenario_months.get(month.month, base)
        assert tuple(b.benefit for b in month.benefits) == BENEFITS
        for item in month.benefits:
            assert item.baseline.amount == base[item.benefit], (month.month, item.benefit)
            assert item.scenario.amount == want[item.benefit], (month.month, item.benefit)
            assert item.difference == want[item.benefit] - base[item.benefit]
        assert month.baseline_wages == base["wages"]
        assert month.scenario_wages == want["wages"]
        baseline_total = sum(base.values(), Money.zero())
        scenario_total = sum(want.values(), Money.zero())
        assert month.baseline_total == baseline_total
        assert month.scenario_total == scenario_total
        assert month.total_difference == scenario_total - baseline_total
        expected_total_difference += scenario_total - baseline_total
    assert result.total_difference == expected_total_difference
    assert list(result.what_changes) == case["what_changes"]
    assert result.type is ScenarioType(case["type"])
    assert result.current_month == NOVEMBER


def test_every_golden_case_of_the_specs_is_in_the_case_file() -> None:
    covered = {(c["type"], c["golden"]) for c in CASES["cases"] if "golden" in c}
    golden = {(spec.type.value, g.name) for spec in SPECS.values() for g in spec.golden_cases}
    assert covered == golden


def test_the_four_aleksi_like_runs_are_in_the_case_file() -> None:
    runs = {c["id"]: c for c in CASES["cases"] if c["baseline"] == "aleksi_like"}
    assert (
        runs["aleksi_takes_a_job_at_1600_for_three_months"]["inputs"]["gross_monthly_pay"] == 1600
    )
    assert runs["aleksis_job_ends"]["type"] == "job_ends"
    assert runs["aleksi_moves_to_helsinki_at_950"]["inputs"]["municipality"] == "091"
    assert runs["aleksis_partner_with_2000_moves_in"]["inputs"]["others_income"] == 2000


def test_2027_amounts_are_estimated_on_parameters_assumed_unchanged() -> None:
    result = run_on(ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline("aleksi_like"))
    for month in result.months:
        expected = (
            ProvenanceKind.CALCULATED if month.month.year == 2026 else ProvenanceKind.ESTIMATED
        )
        for item in month.benefits:
            assert item.baseline.provenance is expected, (month.month, item.benefit)
            assert item.scenario.provenance is expected, (month.month, item.benefit)


def test_where_a_decision_pays_another_amount_the_result_says_so() -> None:
    result = run_on(ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline("aleksi_like"))
    for month in result.months:
        housing = month.benefit(HA)
        # The synthetic letter's 412 EUR (D3) against the rules' 157,15.
        assert housing.paid is not None
        assert housing.paid.amount == cents("412.00")
        assert housing.paid.provenance is ProvenanceKind.DOCUMENT
        assert housing.paid.decision.type is ObjectType.DECISION
        assert housing.paid_differs
        # The decision's 37,21 a day x 21,5 = 800,02 (D14), shown; not a difference: the letter
        # states the full daily rate, the month's payment is adjusted by the wages.
        yleistuki = month.benefit(YT)
        assert yleistuki.paid is not None and yleistuki.paid.amount == cents("800.02")
        assert yleistuki.paid.provenance is ProvenanceKind.CALCULATED
        assert not yleistuki.paid_differs
        assert month.benefit(TT).paid is None and not month.benefit(TT).paid_differs
        # Like with like: the baseline is the rules' amount, not the decision's (ADR-0029).
        assert housing.baseline.amount == cents("157.15")


def test_a_paid_amount_within_a_euro_of_the_baseline_doesnt_differ() -> None:
    # Housing allowance 157,15 by the rules, a letter paying 157,50.
    case = aleksi_like()
    decisions = tuple(
        d.evolve(amount=cents("157.50")) if d.benefit is HA else d for d in case.decisions
    )
    on = baseline_of(case.evolve(decisions=decisions))
    result = run_on(ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, on)
    november = result.months[0].benefit(HA)
    assert november.paid is not None and november.paid.amount == cents("157.50")
    assert not november.paid_differs


def test_each_benefit_has_a_trace_for_the_first_month_that_changes() -> None:
    (golden,) = [
        g
        for g in SPECS[ScenarioType.MOVE_OR_RENT_CHANGE].golden_cases
        if g.name == "move_to_helsinki"
    ]
    result = run_on(ScenarioType.MOVE_OR_RENT_CHANGE, golden.inputs, baseline("aleksi_like"))
    assert tuple(t.benefit for t in result.traces) == BENEFITS
    january = date(2027, 1, 1)

    housing = result.trace(HA)
    assert housing.month == january and housing.amount_changes
    assert housing.baseline.month == housing.scenario.month == january
    municipality = housing.scenario.step("housing_allowance.municipality_group").inputs[0]
    assert municipality.value == CodeValue(value="091")
    assert municipality.provenance is ProvenanceKind.USER
    assert housing.baseline.step("housing_allowance.municipality_group").inputs[0].value == (
        CodeValue(value="837")
    )

    # Yleistuki doesn't change: its trace is of the first month whose inputs change.
    yleistuki = result.trace(YT)
    assert yleistuki.month == january and not yleistuki.amount_changes


def test_yleistuki_applies_only_to_a_person_receiving_it_or_unemployed_or_part_time() -> None:
    result = run_on(
        ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline("full_time_worker")
    )
    november, december = result.months[0], result.months[1]
    # Full-time work, no yleistuki: the rules' amount for 2 500 EUR would be 0 anyway, but it
    # doesn't apply at all.
    assert not november.benefit(YT).baseline.applies
    assert not november.benefit(YT).scenario.applies
    assert november.benefit(YT).baseline.amount == Money.zero()
    # Unemployed from December: it applies, and housing allowance counts it.
    assert not december.benefit(YT).baseline.applies
    assert december.benefit(YT).scenario.applies
    assert december.benefit(YT).scenario.amount == cents("800.02")
    assert all(item.scenario.applies for item in december.benefits)


def test_a_benefit_that_doesnt_apply_says_so_in_its_trace() -> None:
    result = run_on(
        ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline("full_time_worker")
    )
    yleistuki = result.trace(YT)
    assert yleistuki.month == date(2026, 12, 1) and yleistuki.amount_changes
    assert yleistuki.baseline.reason is ReasonCode.YLEISTUKI_NOT_APPLICABLE
    assert yleistuki.baseline.steps == ()
    assert yleistuki.scenario.reason is None
    assert yleistuki.scenario.step("yleistuki.monthly").result == MoneyValue(value=cents("800.02"))


def test_the_situation_of_a_job_lasts_as_long_as_the_job() -> None:
    inputs = {**TAKE_JOB, "duration": "one_month"}
    result = run_on(ScenarioType.TAKE_JOB, inputs, baseline("unemployed_non_recipient"))
    december, january = result.months[1].benefit(YT), result.months[2].benefit(YT)
    assert not december.scenario.applies
    assert january.scenario.applies and january.scenario.amount == cents("800.02")


def test_full_time_work_while_receiving_yleistuki_is_disclosed() -> None:
    result = run_on(ScenarioType.TAKE_JOB, TAKE_JOB, baseline("aleksi_like"))
    yleistuki = result.trace(YT)
    assert yleistuki.month == date(2026, 12, 1)
    assert Assumption.FULL_TIME_WORK_ADJUSTED in yleistuki.scenario.assumptions
    assert Assumption.FULL_TIME_WORK_ADJUSTED not in yleistuki.baseline.assumptions
    # The other benefits' traces don't carry it.
    assert Assumption.FULL_TIME_WORK_ADJUSTED not in result.trace(HA).scenario.assumptions


def test_a_non_recipient_working_part_time_gets_yleistuki_counted() -> None:
    # Situation part-time work, not receiving it: the rules' amount applies (ADR-0028).
    case = full_time_worker()
    facts = tuple(
        f.evolve(value=CodeValue(value="part_time_work")) if f.key == "situation.main" else f
        for f in case.facts
    )
    result = run_on(
        ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline_of(case.evolve(facts=facts))
    )
    # 2 500 EUR of wages: 37,21 - 0,5 x 2 500 / 21,5 < 0 -> 0, but it applies.
    assert result.months[0].benefit(YT).baseline.applies
    assert result.months[0].benefit(YT).baseline.amount == Money.zero()


# --- Inputs refused with the input's name --------------------------------------------------------

TAKE_JOB = {
    "gross_monthly_pay": 1600,
    "work_time": "full_time",
    "start_month": date(2026, 12, 1),
    "duration": "three_months",
    "replaces_current_job": True,
}
MOVE = {
    "moves": True,
    "from_month": date(2026, 12, 1),
    "rent": 950,
    "utilities": 25,
    "municipality": "091",
}
HOUSEHOLD = {"from_month": date(2026, 12, 1), "adults": 2, "children": 0, "others_income": 2000}


@pytest.mark.parametrize(
    ("kind", "inputs", "name"),
    [
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "gross_monthly_pay": 0}, "gross_monthly_pay"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "gross_monthly_pay": 20001}, "gross_monthly_pay"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "gross_monthly_pay": 1600.5}, "gross_monthly_pay"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "start_month": date(2027, 3, 1)}, "start_month"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "start_month": date(2026, 10, 1)}, "start_month"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "start_month": date(2026, 12, 2)}, "start_month"),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "work_time": "nights"}, "work_time"),
        (
            ScenarioType.TAKE_JOB,
            {**TAKE_JOB, "replaces_current_job": "yes"},
            "replaces_current_job",
        ),
        (
            ScenarioType.TAKE_JOB,
            {k: v for k, v in TAKE_JOB.items() if k != "duration"},
            "duration",
        ),
        (ScenarioType.TAKE_JOB, {**TAKE_JOB, "bonus": 100}, "bonus"),
        (ScenarioType.JOB_ENDS, {"last_pay_month": date(2027, 3, 1)}, "last_pay_month"),
        (ScenarioType.MOVE_OR_RENT_CHANGE, {**MOVE, "rent": 10001}, "rent"),
        (ScenarioType.MOVE_OR_RENT_CHANGE, {**MOVE, "utilities": -1}, "utilities"),
        (ScenarioType.MOVE_OR_RENT_CHANGE, {**MOVE, "municipality": "91"}, "municipality"),
        # Three digits, but not a municipality of the reference tables.
        (ScenarioType.MOVE_OR_RENT_CHANGE, {**MOVE, "municipality": "999"}, "municipality"),
        (ScenarioType.HOUSEHOLD_CHANGE, {**HOUSEHOLD, "adults": 0}, "adults"),
        (ScenarioType.HOUSEHOLD_CHANGE, {**HOUSEHOLD, "children": 11}, "children"),
        (ScenarioType.HOUSEHOLD_CHANGE, {**HOUSEHOLD, "others_income": 20001}, "others_income"),
    ],
)
def test_inputs_outside_the_specs_limits_are_refused_with_their_name(
    kind: ScenarioType, inputs: Mapping[str, object], name: str
) -> None:
    with pytest.raises(ScenarioInputError) as raised:
        run_on(kind, inputs, baseline("aleksi_like"))
    assert raised.value.input_name == name


# --- Months the rules can't compute -----------------------------------------------------------


def test_a_move_to_aland_is_refused_by_the_rules_with_a_reason() -> None:
    inputs = {**MOVE, "municipality": "478"}
    result = run_on(ScenarioType.MOVE_OR_RENT_CHANGE, inputs, baseline("aleksi_like"))
    november, december = result.months[0], result.months[1]
    assert november.scenario_total == november.baseline_total
    for item in december.benefits:
        assert item.scenario.amount is None and item.difference is None
        assert item.scenario.reason is ReasonCode.ALAND_MUNICIPALITY
        assert item.baseline.amount is not None
    assert december.scenario_total is None and december.total_difference is None
    assert result.total_difference is None


def test_a_case_file_without_income_gives_months_refused_with_the_missing_fact() -> None:
    case = aleksi_like()
    facts = tuple(f for f in case.facts if not f.key.startswith("income."))
    result = run_on(
        ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline_of(case.evolve(facts=facts))
    )
    for month in result.months:
        assert month.baseline_wages is None and month.scenario_total is None
        for item in month.benefits:
            for side in (item.baseline, item.scenario):
                assert side.amount is None and side.reason is ReasonCode.MISSING_FACT
                assert side.missing == ("income.earned_monthly_gross",)
    assert result.trace(HA).baseline.reason is ReasonCode.MISSING_FACT


def test_a_change_the_engine_cant_apply_is_refused() -> None:
    spec = SPECS[ScenarioType.MOVE_OR_RENT_CHANGE]
    first = spec.changes[0]
    broken = spec.evolve(changes=(first.evolve(fact_key="housing.type"), *spec.changes[1:]))
    with pytest.raises(ValueError, match=r"housing\.type"):
        run_on(ScenarioType.MOVE_OR_RENT_CHANGE, MOVE, baseline("aleksi_like"), spec=broken)


# --- The result and the baseline ----------------------------------------------------------------


def test_the_result_carries_the_changes_and_round_trips_through_json() -> None:
    result = run_on(ScenarioType.TAKE_JOB, TAKE_JOB, baseline("aleksi_like"))
    assert [c.fact_key for c in result.changes] == [
        "income.earned_monthly_gross",
        "situation.main",
    ]
    assert result.spec_version == SPECS[ScenarioType.TAKE_JOB].version
    assert result.rules_version == "2026-11-10"
    assert ScenarioResult.model_validate(result.to_json()) == result


def test_a_baseline_is_six_consecutive_months_from_the_current_month() -> None:
    on = baseline("aleksi_like")
    assert tuple(m.month for m in on.months) == SIX_MONTHS
    with pytest.raises(ValueError, match="six months"):
        Baseline(current_month=NOVEMBER, months=on.months[1:])
    with pytest.raises(ValueError, match="six months"):
        Baseline(current_month=date(2026, 10, 1), months=on.months)


def test_the_baseline_reads_the_case_file_month_by_month() -> None:
    on = baseline("aleksi_like")
    november = on.months[0]
    assert november.inputs is not None and november.receives_yleistuki
    assert november.situation == "unemployed"
    assert {p.benefit for p in november.paid} == {HA, YT}
    # The housing allowance decision ends on 30.4.2027, the last month shown.
    assert {p.benefit for p in on.months[-1].paid} == {HA, YT}


def test_the_wages_carry_their_provenance_and_carried_forward_wages_are_an_estimate() -> None:
    # Task 6.11 review: the month's own wages keep the fact's provenance, wages carried forward
    # from an earlier month are an estimate (D17), the wages of the scenario are told by the user;
    # a carried wage plus a second job's pay is still an estimate.
    september = date(2026, 9, 1)
    on = baseline_of(aleksi_like(), september)
    job = {
        "gross_monthly_pay": 1600,
        "work_time": "part_time",
        "start_month": date(2026, 10, 1),
        "duration": "one_month",
    }
    replacing = run_on(ScenarioType.TAKE_JOB, job | {"replaces_current_job": True}, on)
    beside = run_on(ScenarioType.TAKE_JOB, job | {"replaces_current_job": False}, on)

    first, october = replacing.months[0], replacing.months[1]
    assert first.baseline_wages_provenance is ProvenanceKind.USER
    assert first.scenario_wages_provenance is ProvenanceKind.USER
    assert october.baseline_wages_provenance is ProvenanceKind.ESTIMATED
    assert october.scenario_wages_provenance is ProvenanceKind.USER
    assert beside.months[1].scenario_wages_provenance is ProvenanceKind.ESTIMATED


def test_a_month_without_its_facts_has_no_wages_provenance() -> None:
    result = run_on(ScenarioType.JOB_ENDS, {"last_pay_month": NOVEMBER}, baseline_of(CaseFile()))

    assert (result.months[0].baseline_wages, result.months[0].baseline_wages_provenance) == (
        None,
        None,
    )
