"""Free-form changes (task 11.2, ADR-0033): `run_changes` computes the six months of `run` from
changes given directly, through the same core, and `check_free_changes` accepts a change of one
of the eight fact keys the engine applies within the widest limits a catalog spec allows, or
refuses it naming its index and field.

The combined cases' month-by-month amounts are in `cases/changes.yaml`, each with its
derivation. TEST values, synthetic households.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from scenario_support import NOVEMBER, SPECS, baseline, cents, served_parameters

from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.scenarios import (
    MAX_FREE_CHANGES,
    ChangeLimit,
    ChangeMode,
    ChangeRefusal,
    FreeChange,
    InputKind,
    ResolvedChange,
    add_months,
    check_free_changes,
    check_inputs,
    resolve_changes,
)
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    ChangesResult,
    ScenarioResult,
    free_change_limits,
    run,
    run_changes,
)
from raindeer.engines.scenarios.baseline import Baseline

CASES_DIR = Path(__file__).parent / "cases"
CASES: dict[str, Any] = yaml.safe_load((CASES_DIR / "changes.yaml").read_text())
# The Aleksi-like baseline month, as cases/scenarios.yaml derives it.
SCENARIO_CASES: dict[str, Any] = yaml.safe_load((CASES_DIR / "scenarios.yaml").read_text())
BASE_ROW: dict[str, Any] = SCENARIO_CASES["baselines"]["aleksi_like"]["month"]
LIMITS = free_change_limits(SPECS.values(), REFERENCE_TABLES)
BASELINES = ("aleksi_like", "full_time_worker", "unemployed_non_recipient")
EARNED = "income.earned_monthly_gross"


def _row(values: Mapping[str, Any]) -> dict[str, Money]:
    return {name: cents(f"{float(amount):.2f}") for name, amount in values.items()}


def _changes(given: Sequence[object]) -> tuple[FreeChange, ...]:
    return check_free_changes(given, LIMITS, NOVEMBER)


def _run_changes(changes: Sequence[ResolvedChange | FreeChange], on: Baseline) -> ChangesResult:
    return run_changes(changes, on, served_parameters(), REFERENCE_TABLES)


def _same_six_months(result: ChangesResult, expected: ScenarioResult) -> None:
    assert result.rules_version == expected.rules_version
    assert result.current_month == expected.current_month
    assert result.changes == expected.changes
    assert result.months == expected.months
    assert result.total_difference == expected.total_difference
    assert result.traces == expected.traces


# --- One core: a spec's resolved changes give `run`'s result ---------------------------------


GOLDEN = [
    pytest.param(kind, golden.name, on, id=f"{golden.name}-{on}")
    for kind, spec in SPECS.items()
    for golden in spec.golden_cases
    for on in BASELINES
]


@pytest.mark.parametrize(("kind", "name", "on"), GOLDEN)
def test_run_changes_on_a_specs_resolved_changes_gives_runs_months_totals_and_traces(
    kind: ScenarioType, name: str, on: str
) -> None:
    spec = SPECS[kind]
    (golden,) = [g for g in spec.golden_cases if g.name == name]
    household = baseline(on, golden.current_month)
    expected = run(spec, golden.inputs, household, served_parameters(), REFERENCE_TABLES)
    changes = resolve_changes(spec, check_inputs(spec, golden.inputs, golden.current_month))

    _same_six_months(_run_changes(changes, household), expected)


def test_a_catalog_type_said_as_free_changes_gives_the_catalog_types_result() -> None:
    household = baseline("aleksi_like")
    expected = run(
        SPECS[ScenarioType.JOB_ENDS],
        {"last_pay_month": NOVEMBER},
        household,
        served_parameters(),
        REFERENCE_TABLES,
    )
    changes = _changes(
        [
            {"fact_key": EARNED, "value": 0, "first_month": date(2026, 12, 1), "months": 6},
            {"fact_key": "situation.main", "value": "unemployed", "first_month": "2026-12-01"},
        ]
    )

    _same_six_months(_run_changes(changes, household), expected)


# --- Combined changes --------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["id"])
def test_each_combined_case_gives_its_month_by_month_amounts(case: Mapping[str, Any]) -> None:
    result = _run_changes(_changes(case["changes"]), baseline("aleksi_like"))
    base = _row(BASE_ROW)
    scenario_months = {
        date.fromisoformat(f"{month}-01"): _row(values)
        for month, values in case["scenario"].items()
    }
    assert set(scenario_months) <= {m.month for m in result.months}

    expected_total_difference = Money.zero()
    for month in result.months:
        want = scenario_months.get(month.month, base)
        for item in month.benefits:
            assert item.baseline.amount == base[item.benefit], (month.month, item.benefit)
            assert item.scenario.amount == want[item.benefit], (month.month, item.benefit)
            assert item.difference == want[item.benefit] - base[item.benefit]
        assert month.baseline_wages == base["wages"]
        assert month.scenario_wages == want["wages"], month.month
        scenario_total = sum(want.values(), Money.zero())
        assert month.scenario_total == scenario_total
        assert month.total_difference == scenario_total - sum(base.values(), Money.zero())
        expected_total_difference += scenario_total - sum(base.values(), Money.zero())
    assert result.total_difference == expected_total_difference
    assert tuple(t.benefit for t in result.traces) == (
        BenefitCode.YLEISTUKI,
        BenefitCode.HOUSING_ALLOWANCE,
        BenefitCode.TOIMEENTULOTUKI,
    )


def test_the_result_carries_the_changes_and_round_trips_through_json() -> None:
    (case,) = [c for c in CASES["cases"] if c["id"] == "aleksi_takes_a_job_and_moves_to_helsinki"]
    result = _run_changes(_changes(case["changes"]), baseline("aleksi_like"))
    assert [c.fact_key for c in result.changes] == [c["fact_key"] for c in case["changes"]]
    assert result.changes[0].months == 3 and result.changes[0].restore_month is None
    assert result.changes[1].months == 3 and result.changes[2].months is None
    housing = result.trace(BenefitCode.HOUSING_ALLOWANCE)
    assert housing.month == date(2026, 12, 1) and housing.amount_changes
    assert ChangesResult.model_validate(result.to_json()) == result


# --- The checked changes -----------------------------------------------------------------------


def test_the_limits_are_the_widest_a_catalog_spec_allows() -> None:
    # Earned income: take_job's pay from 1 to 20 000, job_ends' constant 0.
    assert LIMITS[EARNED] == ChangeLimit(kind=InputKind.MONEY, minimum=0, maximum=20000)
    assert LIMITS["household.others_income_monthly_gross"] == ChangeLimit(
        kind=InputKind.MONEY, minimum=0, maximum=20000
    )
    assert LIMITS["housing.rent_monthly"] == ChangeLimit(
        kind=InputKind.MONEY, minimum=0, maximum=10000
    )
    assert LIMITS["housing.utilities_monthly"] == ChangeLimit(
        kind=InputKind.MONEY, minimum=0, maximum=2000
    )
    assert LIMITS["household.adults"] == ChangeLimit(kind=InputKind.INTEGER, minimum=1, maximum=10)
    assert LIMITS["household.children"] == ChangeLimit(
        kind=InputKind.INTEGER, minimum=0, maximum=10
    )
    assert LIMITS["situation.main"] == ChangeLimit(
        kind=InputKind.CHOICE, codes=("full_time_work", "part_time_work", "unemployed")
    )
    municipality = LIMITS["housing.municipality"]
    assert municipality.kind is InputKind.MUNICIPALITY
    assert set(municipality.codes or ()) == set(REFERENCE_TABLES.municipalities)
    assert len(LIMITS) == 8


def test_a_change_is_checked_into_typed_values() -> None:
    (earned, adults, situation, municipality) = _changes(
        [
            {
                "fact_key": EARNED,
                "mode": "add",
                "value": Decimal("900.50"),
                "first_month": NOVEMBER,
            },
            {"fact_key": "household.adults", "mode": "add", "value": 1, "first_month": NOVEMBER},
            {"fact_key": "situation.main", "value": "part_time_work", "first_month": NOVEMBER},
            {
                "fact_key": "housing.municipality",
                "value": "091",
                "first_month": date(2027, 4, 1),
                "months": 1,
            },
        ]
    )
    assert earned == FreeChange(
        fact_key=EARNED,
        mode=ChangeMode.ADD,
        value=MoneyValue(value=cents("900.50")),
        first_month=NOVEMBER,
    )
    assert adults.value == IntegerValue(value=1) and adults.mode is ChangeMode.ADD
    assert situation.value == CodeValue(value="part_time_work")
    assert situation.mode is ChangeMode.SET and situation.months is None
    assert municipality.months == 1
    assert municipality.resolved() == ResolvedChange(
        fact_key="housing.municipality",
        mode=ChangeMode.SET,
        value=CodeValue(value="091"),
        first_month=date(2027, 4, 1),
        months=1,
    )
    # Money in cents, as the API sends it, is taken as it is.
    (rent,) = _changes(
        [{"fact_key": "housing.rent_monthly", "value": cents("950.00"), "first_month": NOVEMBER}]
    )
    assert rent.value == MoneyValue(value=cents("950.00"))


def _change(**fields: object) -> dict[str, object]:
    return {"fact_key": "housing.rent_monthly", "value": 900, "first_month": NOVEMBER, **fields}


DEC = date(2026, 12, 1)
FEB = date(2027, 2, 1)
REFUSED = [
    # The list as a whole.
    pytest.param([], None, "changes", id="no_change"),
    pytest.param([_change()] * (MAX_FREE_CHANGES + 1), None, "changes", id="nine_changes"),
    # A change that isn't an object, or has a field a change doesn't have.
    pytest.param(["rent 900"], 0, "change", id="not_an_object"),
    pytest.param([_change(), _change(reason="moving")], 1, "reason", id="unknown_field"),
    # The fact key.
    pytest.param([_change(fact_key=None)], 0, "fact_key", id="no_fact_key"),
    pytest.param([_change(fact_key="housing.type")], 0, "fact_key", id="key_not_applied"),
    pytest.param([_change(fact_key="income.other_monthly")], 0, "fact_key", id="other_income"),
    # The mode.
    pytest.param([_change(mode="replace")], 0, "mode", id="unknown_mode"),
    pytest.param(
        [_change(fact_key="housing.municipality", value="091", mode="add")],
        0,
        "mode",
        id="add_to_a_municipality",
    ),
    pytest.param(
        [_change(fact_key="situation.main", value="unemployed", mode="add")],
        0,
        "mode",
        id="add_to_a_situation",
    ),
    # The value: missing, of another type, or outside the limits.
    pytest.param([{"fact_key": EARNED, "first_month": NOVEMBER}], 0, "value", id="no_value"),
    pytest.param([_change(value=10001)], 0, "value", id="rent_above_the_widest_limit"),
    pytest.param([_change(value=-1)], 0, "value", id="negative_rent"),
    pytest.param([_change(value=900.5)], 0, "value", id="a_float"),
    pytest.param([_change(value=Decimal("900.505"))], 0, "value", id="part_of_a_cent"),
    pytest.param([_change(value="900")], 0, "value", id="rent_as_text"),
    pytest.param([_change(value=True)], 0, "value", id="rent_as_a_boolean"),
    pytest.param([_change(fact_key=EARNED, value=20001)], 0, "value", id="pay_above_limit"),
    pytest.param([_change(fact_key="household.adults", value=0)], 0, "value", id="no_adult"),
    pytest.param(
        [_change(fact_key="household.children", value=11)], 0, "value", id="eleven_children"
    ),
    pytest.param(
        [_change(fact_key="household.children", value=Decimal(1))], 0, "value", id="a_decimal_count"
    ),
    pytest.param(
        [_change(fact_key="housing.municipality", value="999")], 0, "value", id="no_municipality"
    ),
    pytest.param(
        [_change(fact_key="housing.municipality", value=91)], 0, "value", id="municipality_number"
    ),
    pytest.param(
        [_change(fact_key="situation.main", value="student")], 0, "value", id="unknown_situation"
    ),
    # The first month: one of the six.
    pytest.param([_change(first_month=None)], 0, "first_month", id="no_first_month"),
    pytest.param([_change(first_month=date(2026, 10, 1))], 0, "first_month", id="before"),
    pytest.param([_change(first_month=date(2027, 5, 1))], 0, "first_month", id="after"),
    pytest.param([_change(first_month=date(2026, 12, 2))], 0, "first_month", id="not_a_first"),
    pytest.param([_change(first_month="December")], 0, "first_month", id="not_a_date"),
    # The months: a whole number from 1 to 6, or none for until the end.
    pytest.param([_change(months=0)], 0, "months", id="zero_months"),
    pytest.param([_change(months=7)], 0, "months", id="seven_months"),
    pytest.param([_change(months="3")], 0, "months", id="months_as_text"),
    pytest.param([_change(months=True)], 0, "months", id="months_as_a_boolean"),
    # Two changes to one key in the same month.
    pytest.param(
        [_change(months=2), _change(fact_key=EARNED), _change(first_month=DEC)],
        2,
        "first_month",
        id="same_key_overlapping",
    ),
    pytest.param(
        [_change(fact_key=EARNED, mode="add"), _change(fact_key=EARNED, first_month=NOVEMBER)],
        1,
        "first_month",
        id="same_key_same_month",
    ),
    # A situation change lasts only as long as an earned-income change (a job's situation): with
    # earned-income changes, one that covers none of its months would be dropped.
    pytest.param(
        [
            _change(fact_key=EARNED, value=1600, months=2),
            _change(fact_key="situation.main", value="full_time_work", first_month=FEB),
        ],
        1,
        "first_month",
        id="situation_after_the_job",
    ),
    pytest.param(
        [
            _change(fact_key="situation.main", value="unemployed", first_month=FEB),
            _change(fact_key=EARNED, value=0, months=1),
            _change(fact_key=EARNED, value=1600, first_month=DEC, months=1),
        ],
        0,
        "first_month",
        id="situation_no_earned_change_covers",
    ),
    # Its first month within the job, its later months after it: those would be dropped.
    pytest.param(
        [
            _change(fact_key=EARNED, value=1600, months=2),
            _change(fact_key="situation.main", value="full_time_work", first_month=DEC),
        ],
        1,
        "months",
        id="situation_outlasts_the_job",
    ),
]


@pytest.mark.parametrize(("given", "index", "field"), REFUSED)
def test_each_refusal_names_the_changes_index_and_field(
    given: Sequence[object], index: int | None, field: str
) -> None:
    with pytest.raises(ChangeRefusal) as raised:
        _changes(given)
    assert (raised.value.index, raised.value.field) == (index, field)
    where = "changes" if index is None else f"changes[{index}].{field}"
    assert str(raised.value).startswith(f"{where}: ")


def test_changes_to_one_key_in_months_after_each_other_are_taken() -> None:
    # A job for two months, then none: the same key, no month in common.
    changes = _changes(
        [
            {"fact_key": EARNED, "value": 1600, "first_month": NOVEMBER, "months": 2},
            {"fact_key": EARNED, "value": 0, "first_month": date(2027, 1, 1)},
        ]
    )
    assert [c.first_month for c in changes] == [NOVEMBER, date(2027, 1, 1)]


def test_a_situation_change_within_its_earned_income_changes_is_taken() -> None:
    # Two jobs one after the other cover the situation's three months between them.
    changes = _changes(
        [
            {"fact_key": EARNED, "value": 1600, "first_month": NOVEMBER, "months": 1},
            {"fact_key": EARNED, "value": 1800, "first_month": DEC, "months": 2},
            {
                "fact_key": "situation.main",
                "value": "full_time_work",
                "first_month": NOVEMBER,
                "months": 3,
            },
        ]
    )
    assert [c.fact_key for c in changes] == [EARNED, EARNED, "situation.main"]


def test_eight_changes_are_taken() -> None:
    # One rent per month of the six, and the household.
    given: list[object] = [
        {
            "fact_key": "housing.rent_monthly",
            "value": 700 + i,
            "first_month": add_months(NOVEMBER, i),
            "months": 1,
        }
        for i in range(6)
    ]
    given += [
        {"fact_key": "household.adults", "value": 2, "first_month": NOVEMBER},
        {"fact_key": "household.children", "value": 1, "first_month": NOVEMBER},
    ]
    assert len(_changes(given)) == MAX_FREE_CHANGES


def test_run_changes_refuses_a_fact_the_engine_doesnt_apply_with_its_index() -> None:
    applied = ResolvedChange(
        fact_key="housing.rent_monthly",
        mode=ChangeMode.SET,
        value=MoneyValue(value=cents("900.00")),
        first_month=NOVEMBER,
    )
    other = applied.evolve(fact_key="housing.type", value=CodeValue(value="rental"))
    with pytest.raises(ChangeRefusal) as raised:
        _run_changes([applied, other], baseline("aleksi_like"))
    assert (raised.value.index, raised.value.field) == (1, "fact_key")


def test_run_changes_refuses_a_municipality_the_tables_dont_have() -> None:
    unknown = FreeChange(
        fact_key="housing.municipality", value=CodeValue(value="999"), first_month=NOVEMBER
    )
    with pytest.raises(ChangeRefusal) as raised:
        _run_changes([unknown], baseline("aleksi_like"))
    assert (raised.value.index, raised.value.field) == (0, "value")
