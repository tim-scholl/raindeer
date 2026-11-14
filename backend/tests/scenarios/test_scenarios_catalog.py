"""Scenario specs, `docs/catalog/scenarios` (ADR-0029, task 6.9).

The repository's four specs load and their golden cases resolve to the changes they state. The
loader's refusals are pinned on a copy of a real spec, one change each. The cited sections are
checked against the corpus fixtures in `tests/corpus/test_corpus_scenario_citations.py`.
"""

import copy
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from raindeer.domain.fact_keys import FactCategory, Unit, fact_key
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.scenarios import (
    MAX_START_OFFSET,
    SCENARIO_MONTHS,
    ChangeMode,
    InputKind,
    ScenarioInputError,
    ScenarioSpec,
    WhatChangesKind,
    check_inputs,
    resolve_changes,
)
from raindeer.domain.values import CodeValue, FactValueType, IntegerValue, Money, MoneyValue
from raindeer.scenarios.catalog import (
    SCENARIO_SPECS_DIR,
    ScenarioSpecError,
    load_scenario_specs,
    spec_problems,
)

SPECS = load_scenario_specs()
NOW = date(2026, 11, 1)


def raw(scenario_type: ScenarioType) -> dict[str, Any]:
    text = (SCENARIO_SPECS_DIR / f"{scenario_type}.yaml").read_text(encoding="utf-8")
    loaded = yaml.safe_load(text)
    assert isinstance(loaded, dict)
    return loaded


def load_broken(tmp_path: Path, spec: dict[str, Any], name: str | None = None) -> None:
    (tmp_path / f"{name or spec['type']}.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    load_scenario_specs(tmp_path)


def the_input(spec: dict[str, Any], name: str) -> dict[str, Any]:
    (found,) = [i for i in spec["inputs"] if i["name"] == name]
    return found


# --- The repository's specs ----------------------------------------------------------------------


def test_the_four_specs_load_from_docs() -> None:
    assert SCENARIO_SPECS_DIR.parts[-3:] == ("docs", "catalog", "scenarios")
    assert set(SPECS) == set(ScenarioType)
    for scenario_type, spec in SPECS.items():
        assert spec.type is scenario_type
        assert spec_problems(spec) == []


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_each_spec_has_two_golden_cases_that_resolve_as_stated(
    scenario_type: ScenarioType,
) -> None:
    spec = SPECS[scenario_type]
    assert len(spec.golden_cases) >= 2
    for case in spec.golden_cases:
        inputs = check_inputs(spec, case.inputs, case.current_month)
        got = [
            (c.fact_key, c.mode, c.first_month, c.months, c.restore_month, c.value)
            for c in resolve_changes(spec, inputs)
        ]
        want = [
            (
                e.fact_key,
                e.mode,
                e.first_month,
                e.months,
                e.restore_month,
                _fact_value(e.fact_key, e.value),
            )
            for e in case.changes
        ]
        assert got == want, case.name


def _fact_value(key: str, value: Any) -> Any:
    match fact_key(key).value_type:
        case FactValueType.MONEY:
            return MoneyValue(value=Money(cents=value * 100))
        case FactValueType.INTEGER:
            return IntegerValue(value=value)
        case _:
            return CodeValue(value=value)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_what_changes_items_cite_a_source_unless_the_trace_does(
    scenario_type: ScenarioType,
) -> None:
    items = SPECS[scenario_type].what_changes
    assert items
    assert any(i.kind is WhatChangesKind.CALCULATED for i in items)
    for item in items:
        assert (item.source is None) == (item.kind is WhatChangesKind.CALCULATED), item.code


def test_no_v1_spec_creates_an_obligation() -> None:
    assert all(spec.on_confirm.obligations == () for spec in SPECS.values())


def test_the_household_income_fact_key_is_money_and_not_periodic() -> None:
    key = fact_key("household.others_income_monthly_gross")
    assert key.value_type is FactValueType.MONEY
    assert key.unit is Unit.EUR_PER_MONTH
    assert key.category is FactCategory.HOUSEHOLD
    assert not key.periodic


def test_horizon_and_start_window_are_the_decided_ones() -> None:
    assert (SCENARIO_MONTHS, MAX_START_OFFSET) == (6, 3)


# --- What resolving a case gives -----------------------------------------------------------------


def test_a_job_beside_the_current_one_adds_and_a_replacing_job_sets() -> None:
    spec = SPECS[ScenarioType.TAKE_JOB]
    base = {
        "gross_monthly_pay": 1600,
        "work_time": "full_time",
        "start_month": date(2026, 12, 1),
        "duration": "until_further_notice",
    }
    for replaces, mode in ((True, ChangeMode.SET), (False, ChangeMode.ADD)):
        inputs = check_inputs(spec, base | {"replaces_current_job": replaces}, NOW)
        income, *rest = resolve_changes(spec, inputs)
        assert income.fact_key == "income.earned_monthly_gross"
        assert (income.mode, income.months) == (mode, 6)
        assert income.value == MoneyValue(value=Money(cents=160000))
        # The main situation changes only when the new job takes the place of the old one.
        assert [(c.fact_key, c.months, c.value) for c in rest] == (
            [("situation.main", None, CodeValue(value="full_time_work"))] if replaces else []
        )


def _item(scenario_type: ScenarioType, code: str) -> Any:
    (found,) = [i for i in SPECS[scenario_type].what_changes if i.code == code]
    return found


def test_a_job_of_a_set_duration_gives_the_month_after_it_back_its_earlier_income() -> None:
    # Owner, task 6.11 review: confirming writes that month too, so the facts match the result.
    spec = SPECS[ScenarioType.TAKE_JOB]
    base = {
        "gross_monthly_pay": 1600,
        "work_time": "full_time",
        "start_month": date(2026, 12, 1),
        "replaces_current_job": False,
    }
    for duration, restore in (
        ("one_month", date(2027, 1, 1)),
        ("three_months", date(2027, 3, 1)),
        ("six_months", date(2027, 6, 1)),
        ("until_further_notice", None),
    ):
        (change,) = resolve_changes(spec, check_inputs(spec, base | {"duration": duration}, NOW))
        assert change.restore_month == restore, duration
    for change in SPECS[ScenarioType.JOB_ENDS].changes:
        assert change.restore_after is None


def test_the_move_item_fires_for_a_move_and_the_rent_item_for_a_rent_change_only() -> None:
    spec = SPECS[ScenarioType.MOVE_OR_RENT_CHANGE]
    assert spec.input("moves").kind is InputKind.BOOLEAN
    move = _item(
        ScenarioType.MOVE_OR_RENT_CHANGE, "report_housing_change_to_kela_housing_allowance"
    )
    assert (move.when.input, move.when.equals) == ("moves", True)
    assert move.source.section == "20"
    rent = _item(ScenarioType.MOVE_OR_RENT_CHANGE, "report_rent_decrease_to_kela_housing_allowance")
    assert (rent.when.input, rent.when.equals) == ("moves", False)
    assert (rent.source.statute, rent.source.section) == ("938/2014", "20")
    # The threshold can't be evaluated by `when`, so the text names it.
    assert "50 euroa" in rent.source.quote.fi and "50 euro" in rent.source.quote.sv
    assert "50 euros" in rent.text_en


def test_the_income_item_of_a_new_job_names_the_threshold() -> None:
    item = _item(ScenarioType.TAKE_JOB, "report_income_to_kela_housing_allowance")
    assert "400 euroa" in item.source.quote.fi and "400 euro" in item.source.quote.sv
    assert "400 euros" in item.text_en


# --- Inputs are checked against the spec ---------------------------------------------------------

TAKE_JOB_INPUTS: dict[str, Any] = {
    "gross_monthly_pay": 1600,
    "work_time": "part_time",
    "start_month": date(2026, 12, 1),
    "duration": "one_month",
    "replaces_current_job": False,
}


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"gross_monthly_pay": 0}, "gross_monthly_pay"),
        ({"gross_monthly_pay": 20001}, "gross_monthly_pay"),
        ({"gross_monthly_pay": 1600.5}, "gross_monthly_pay"),
        ({"gross_monthly_pay": True}, "gross_monthly_pay"),
        ({"gross_monthly_pay": "1600"}, "gross_monthly_pay"),
        ({"work_time": "overtime"}, "work_time"),
        ({"start_month": date(2026, 10, 1)}, "start_month"),
        ({"start_month": date(2027, 3, 1)}, "start_month"),
        ({"start_month": date(2026, 12, 15)}, "start_month"),
        ({"start_month": "2026-12"}, "start_month"),
        ({"start_month": datetime(2026, 12, 1)}, "start_month"),
        ({"gross_monthly_pay": Decimal("NaN")}, "gross_monthly_pay"),
        ({"gross_monthly_pay": Decimal("Infinity")}, "gross_monthly_pay"),
        ({"duration": "two_months"}, "duration"),
        ({"replaces_current_job": "yes"}, "replaces_current_job"),
        ({"replaces_current_job": None}, "replaces_current_job"),
    ],
)
def test_an_input_outside_the_limits_is_refused_with_its_name(
    change: dict[str, Any], name: str
) -> None:
    with pytest.raises(ScenarioInputError) as error:
        check_inputs(SPECS[ScenarioType.TAKE_JOB], TAKE_JOB_INPUTS | change, NOW)
    assert error.value.input_name == name


def test_a_missing_required_input_and_an_unknown_input_are_refused() -> None:
    spec = SPECS[ScenarioType.TAKE_JOB]
    without = {k: v for k, v in TAKE_JOB_INPUTS.items() if k != "duration"}
    with pytest.raises(ScenarioInputError) as missing:
        check_inputs(spec, without, NOW)
    assert missing.value.input_name == "duration"
    with pytest.raises(ScenarioInputError) as unknown:
        check_inputs(spec, TAKE_JOB_INPUTS | {"bonus": 5}, NOW)
    assert unknown.value.input_name == "bonus"


def test_the_start_window_runs_from_the_current_month_to_three_months_on() -> None:
    spec = SPECS[ScenarioType.TAKE_JOB]
    for start in (date(2026, 11, 1), date(2027, 2, 1)):
        assert check_inputs(spec, TAKE_JOB_INPUTS | {"start_month": start}, NOW)
    # Across a year end.
    late = date(2026, 12, 1)
    assert check_inputs(spec, TAKE_JOB_INPUTS | {"start_month": date(2027, 3, 1)}, late)


# --- The loader's refusals ----------------------------------------------------------------------


def _unknown_change_key(spec: dict[str, Any]) -> None:
    spec["changes"][0]["fact_key"] = "income.salary"
    spec["on_confirm"]["facts"][0] = "income.salary"


def _unknown_default(spec: dict[str, Any]) -> None:
    the_input(spec, "gross_monthly_pay")["default_from"] = "income.salary"


def _default_of_the_wrong_type(spec: dict[str, Any]) -> None:
    the_input(spec, "gross_monthly_pay")["default_from"] = "household.adults"


def _month_input_with_a_default(spec: dict[str, Any]) -> None:
    the_input(spec, "start_month")["default_from"] = "situation.since"


def _statute_outside_the_registry(spec: dict[str, Any]) -> None:
    item = next(i for i in spec["what_changes"] if i["kind"] == "your_action")
    item["source"]["statute"] = "1/2000"


def _action_without_a_source(spec: dict[str, Any]) -> None:
    item = next(i for i in spec["what_changes"] if i["kind"] == "your_action")
    del item["source"]


def _quote_missing_in_swedish(spec: dict[str, Any]) -> None:
    item = next(i for i in spec["what_changes"] if i["kind"] == "reminder")
    del item["source"]["quote"]["sv"]


def _money_limits_reversed(spec: dict[str, Any]) -> None:
    field = the_input(spec, "gross_monthly_pay")
    field["minimum"], field["maximum"] = 20000, 1


def _money_without_limits(spec: dict[str, Any]) -> None:
    del the_input(spec, "gross_monthly_pay")["maximum"]


def _codes_on_a_money_input(spec: dict[str, Any]) -> None:
    the_input(spec, "gross_monthly_pay")["codes"] = ["a", "b"]


def _month_beyond_the_window(spec: dict[str, Any]) -> None:
    the_input(spec, "start_month")["max_offset"] = 4


def _month_before_the_current_month(spec: dict[str, Any]) -> None:
    the_input(spec, "start_month")["min_offset"] = -1


def _choice_with_one_code(spec: dict[str, Any]) -> None:
    the_input(spec, "work_time")["codes"] = ["part_time"]


def _choice_with_a_repeated_code(spec: dict[str, Any]) -> None:
    the_input(spec, "work_time")["codes"] = ["part_time", "part_time"]


def _boolean_with_limits(spec: dict[str, Any]) -> None:
    the_input(spec, "replaces_current_job")["minimum"] = 0


def _repeated_input(spec: dict[str, Any]) -> None:
    spec["inputs"].append(copy.deepcopy(spec["inputs"][0]))


def _input_that_changes_nothing(spec: dict[str, Any]) -> None:
    spec["inputs"].append({"name": "bonus", "kind": "boolean"})


def _restore_on_a_fact_that_isnt_periodic(spec: dict[str, Any]) -> None:
    spec["changes"][2]["restore_after"] = {}


def _restore_unless_an_unknown_input(spec: dict[str, Any]) -> None:
    spec["changes"][0]["restore_after"]["unless"]["input"] = "tenure"


def _restore_unless_a_benefit(spec: dict[str, Any]) -> None:
    spec["changes"][0]["restore_after"]["unless"] = {"benefits": ["yleistuki"]}


def _golden_restore_that_resolution_doesnt_give(spec: dict[str, Any]) -> None:
    spec["golden_cases"][0]["changes"][0]["restore_month"] = date(2027, 6, 1)


def _change_reads_an_unknown_input(spec: dict[str, Any]) -> None:
    spec["changes"][0]["value"]["input"] = "salary"


def _input_of_the_wrong_kind_for_the_fact(spec: dict[str, Any]) -> None:
    spec["changes"][0]["value"]["input"] = "start_month"


def _start_that_is_not_a_month_input(spec: dict[str, Any]) -> None:
    spec["changes"][0]["from_month"]["input"] = "gross_monthly_pay"


def _map_that_misses_a_code(spec: dict[str, Any]) -> None:
    del spec["changes"][2]["value"]["map"]["part_time"]


def _map_to_a_code_the_fact_doesnt_allow(spec: dict[str, Any]) -> None:
    spec["changes"][2]["value"]["map"]["part_time"] = "retired"


def _months_beyond_the_horizon(spec: dict[str, Any]) -> None:
    spec["changes"][0]["months"]["map"]["until_further_notice"] = 7


def _periodic_fact_without_months(spec: dict[str, Any]) -> None:
    del spec["changes"][0]["months"]


def _months_on_a_fact_that_isnt_periodic(spec: dict[str, Any]) -> None:
    spec["changes"][2]["months"] = {"constant": 3}


def _add_to_a_code_fact(spec: dict[str, Any]) -> None:
    spec["changes"][2]["mode"] = "add"


def _repeated_fact_without_a_condition(spec: dict[str, Any]) -> None:
    del spec["changes"][1]["when"]


def _condition_on_an_unknown_input(spec: dict[str, Any]) -> None:
    spec["changes"][0]["when"]["input"] = "salary"


def _condition_value_of_the_wrong_type(spec: dict[str, Any]) -> None:
    spec["changes"][0]["when"]["equals"] = "full_time"


def _benefit_condition_on_a_change(spec: dict[str, Any]) -> None:
    spec["changes"][0]["when"] = {"benefits": ["yleistuki"]}


def _condition_that_conditions_nothing(spec: dict[str, Any]) -> None:
    spec["what_changes"][2]["when"] = {}


def _repeated_item_code(spec: dict[str, Any]) -> None:
    spec["what_changes"][1]["code"] = spec["what_changes"][0]["code"]


def _confirm_misses_a_changed_fact(spec: dict[str, Any]) -> None:
    spec["on_confirm"]["facts"] = ["income.earned_monthly_gross"]


def _confirm_creates_a_fact_nothing_changes(spec: dict[str, Any]) -> None:
    spec["on_confirm"]["facts"].append("housing.rent_monthly")


def _confirm_with_an_obligation_without_a_source(spec: dict[str, Any]) -> None:
    spec["on_confirm"]["obligations"] = [{"code": "report_income"}]


def _confirm_with_an_obligation_from_outside_the_corpus(spec: dict[str, Any]) -> None:
    spec["on_confirm"]["obligations"] = [
        {
            "code": "report_income",
            "source": {
                "statute": "1/2000",
                "section": "1",
                "quote": {"fi": "TEST", "sv": "TEST"},
            },
        }
    ]


def _one_golden_case(spec: dict[str, Any]) -> None:
    del spec["golden_cases"][1]


def _golden_input_outside_the_limits(spec: dict[str, Any]) -> None:
    spec["golden_cases"][0]["inputs"]["gross_monthly_pay"] = 0


def _golden_change_that_resolution_doesnt_give(spec: dict[str, Any]) -> None:
    spec["golden_cases"][0]["changes"][0]["value"] = 1601


def _golden_case_missing_a_change(spec: dict[str, Any]) -> None:
    del spec["golden_cases"][0]["changes"][1]


def _unknown_field(spec: dict[str, Any]) -> None:
    spec["changes"][0]["valid_to"] = "2027-01-01"


def _unknown_kind(spec: dict[str, Any]) -> None:
    the_input(spec, "work_time")["kind"] = "text"


REFUSED: list[Callable[[dict[str, Any]], None]] = [
    _unknown_change_key,
    _unknown_default,
    _default_of_the_wrong_type,
    _month_input_with_a_default,
    _statute_outside_the_registry,
    _action_without_a_source,
    _quote_missing_in_swedish,
    _money_limits_reversed,
    _money_without_limits,
    _codes_on_a_money_input,
    _month_beyond_the_window,
    _month_before_the_current_month,
    _choice_with_one_code,
    _choice_with_a_repeated_code,
    _boolean_with_limits,
    _repeated_input,
    _input_that_changes_nothing,
    _change_reads_an_unknown_input,
    _restore_on_a_fact_that_isnt_periodic,
    _restore_unless_an_unknown_input,
    _restore_unless_a_benefit,
    _golden_restore_that_resolution_doesnt_give,
    _input_of_the_wrong_kind_for_the_fact,
    _start_that_is_not_a_month_input,
    _map_that_misses_a_code,
    _map_to_a_code_the_fact_doesnt_allow,
    _months_beyond_the_horizon,
    _periodic_fact_without_months,
    _months_on_a_fact_that_isnt_periodic,
    _add_to_a_code_fact,
    _repeated_fact_without_a_condition,
    _condition_on_an_unknown_input,
    _condition_value_of_the_wrong_type,
    _benefit_condition_on_a_change,
    _condition_that_conditions_nothing,
    _repeated_item_code,
    _confirm_misses_a_changed_fact,
    _confirm_creates_a_fact_nothing_changes,
    _confirm_with_an_obligation_without_a_source,
    _confirm_with_an_obligation_from_outside_the_corpus,
    _one_golden_case,
    _golden_input_outside_the_limits,
    _golden_change_that_resolution_doesnt_give,
    _golden_case_missing_a_change,
    _unknown_field,
    _unknown_kind,
]


@pytest.mark.parametrize("break_it", REFUSED, ids=lambda f: f.__name__.strip("_"))
def test_a_broken_spec_is_refused(
    tmp_path: Path, break_it: Callable[[dict[str, Any]], None]
) -> None:
    spec = raw(ScenarioType.TAKE_JOB)
    break_it(spec)
    with pytest.raises(ScenarioSpecError):
        load_broken(tmp_path, spec)


def test_the_unbroken_copy_loads(tmp_path: Path) -> None:
    load_broken(tmp_path, raw(ScenarioType.TAKE_JOB))


def test_a_file_named_for_another_type_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ScenarioSpecError, match="declares type"):
        load_broken(tmp_path, raw(ScenarioType.TAKE_JOB), name="job_ends")


def test_a_file_that_is_not_a_scenario_type_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ScenarioSpecError, match="not a scenario type"):
        load_broken(tmp_path, raw(ScenarioType.TAKE_JOB), name="retire")


def test_a_file_that_is_not_yaml_is_refused(tmp_path: Path) -> None:
    (tmp_path / "take_job.yaml").write_text("- [unclosed\n", encoding="utf-8")
    with pytest.raises(ScenarioSpecError):
        load_scenario_specs(tmp_path)


def test_types_without_a_file_have_no_spec(tmp_path: Path) -> None:
    assert load_scenario_specs(tmp_path) == {}


def test_a_misspelt_benefit_in_a_condition_is_refused(tmp_path: Path) -> None:
    spec = raw(ScenarioType.HOUSEHOLD_CHANGE)
    spec["what_changes"][1]["when"]["benefits"] = ["asumistuki"]
    with pytest.raises(ScenarioSpecError):
        load_broken(tmp_path, spec)


def test_the_spec_model_is_frozen() -> None:
    spec: ScenarioSpec = SPECS[ScenarioType.TAKE_JOB]
    assert spec.inputs[0].kind is InputKind.MONEY
    with pytest.raises(ValueError):
        spec.inputs[0].name = "x"  # type: ignore[misc]
