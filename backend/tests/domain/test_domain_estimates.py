"""AI estimates and simulations in a What if answer (ADR-0033, task 11.3): an estimate's working
recomputes to its stated results and amount, to the cent, or its type refuses it."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.claims import TextRun
from raindeer.domain.corpus import ExternalParameterSource, ParameterUnit
from raindeer.domain.estimates import (
    CatalogSimulation,
    ChangesSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSectionSource,
    EstimateSimulationSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    Simulation,
    StepOperation,
    WorkingError,
    WorkingRefusal,
    check_working,
    recompute,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import ChangeMode, FreeChange
from raindeer.domain.values import Money, MoneyValue

SIMULATION = TypeAdapter[Simulation](Simulation)


def _message(
    value: str, name: str = "subtenant", unit: QuantityUnit = QuantityUnit.EUR_PER_MONTH
) -> EstimateInput:
    return EstimateInput(
        name=name,
        value=Decimal(value),
        unit=unit,
        source=EstimateMessageSource(message_id=new_id()),
    )


def _rent(value: str = "780") -> EstimateInput:
    return EstimateInput(
        name="rent",
        value=Decimal(value),
        unit=QuantityUnit.EUR_PER_MONTH,
        source=EstimateCaseSource(object=ObjectRef(type=ObjectType.FACT, id=new_id())),
    )


def _step(
    name: str,
    operation: StepOperation,
    operands: tuple[str, ...],
    result: str,
    **extra: Any,
) -> EstimateStep:
    return EstimateStep(
        name=name, operation=operation, operands=operands, result=Decimal(result), **extra
    )


def _estimate(**overrides: Any) -> Estimate:
    fields: dict[str, Any] = {
        "id": new_id(),
        "subject": (TextRun(text="Oma osuutesi vuokrasta, kun alivuokralainen maksaa osansa"),),
        "unit": EstimateUnit.EUR_PER_MONTH,
        "amount": Money(cents=48_000),
        "inputs": (_rent(), _message("300")),
        "steps": (_step("own_share", StepOperation.SUBTRACT, ("rent", "subtenant"), "480"),),
        "assumptions": (TextRun(text="Vuokra pysyy ennallaan."),),
    }
    fields.update(overrides)
    return Estimate(**fields)


# --- the working ---------------------------------------------------------------------------------


def test_an_estimate_whose_working_recomputes_is_kept() -> None:
    estimate = _estimate()
    assert estimate.amount == Money(cents=48_000)
    assert recompute(estimate.inputs, estimate.steps) == (Decimal(480),)


@pytest.mark.parametrize(
    ("operation", "operands", "result"),
    [
        (StepOperation.ADD, ("rent", "subtenant", "other"), "1105.50"),
        (StepOperation.SUBTRACT, ("rent", "subtenant"), "480"),
        (StepOperation.MULTIPLY, ("rent", "other"), "19890"),
        (StepOperation.DIVIDE, ("rent", "subtenant"), "2.60"),
        (StepOperation.MINIMUM, ("rent", "subtenant", "other"), "25.50"),
        (StepOperation.MAXIMUM, ("rent", "subtenant", "other"), "780"),
    ],
)
def test_each_operation_recomputes(
    operation: StepOperation, operands: tuple[str, ...], result: str
) -> None:
    inputs = (_rent(), _message("300"), _message("25.50", name="other", unit=QuantityUnit.NUMBER))
    steps = (_step("result", operation, operands, result),)
    (computed,) = recompute(inputs, steps)
    check_working(inputs, steps, Money(cents=int(Decimal(result) * 100)))
    assert round(computed, 2) == Decimal(result)


def test_a_per_cent_is_read_as_a_ratio() -> None:
    inputs = (_rent(), _message("50", name="share", unit=QuantityUnit.PERCENT))
    steps = (_step("half", StepOperation.MULTIPLY, ("rent", "share"), "390"),)
    assert recompute(inputs, steps) == (Decimal(390),)


def test_rounding_takes_halves_up_and_later_steps_read_the_stated_results() -> None:
    inputs = (_rent("100"), _message("3", name="parts", unit=QuantityUnit.NUMBER))
    steps = (
        _step("third", StepOperation.DIVIDE, ("rent", "parts"), "33.3333"),
        _step("rounded", StepOperation.ROUND, ("third",), "33", places=0),
        _step("back", StepOperation.MULTIPLY, ("rounded", "parts"), "99"),
    )
    check_working(inputs, steps, Money(cents=9_900))
    halves = (_message("2.345", name="value", unit=QuantityUnit.NUMBER),)
    (rounded,) = recompute(halves, (_step("r", StepOperation.ROUND, ("value",), "2.35", places=2),))
    assert rounded == Decimal("2.35")


def test_a_step_result_off_by_a_cent_is_refused() -> None:
    with pytest.raises(ValidationError, match=r"steps\[0\]: result_mismatch"):
        _estimate(
            steps=(_step("own_share", StepOperation.SUBTRACT, ("rent", "subtenant"), "480.01"),),
            amount=Money(cents=48_001),
        )


def test_an_amount_that_isnt_the_last_steps_result_is_refused() -> None:
    with pytest.raises(ValidationError, match="amount_mismatch"):
        _estimate(amount=Money(cents=48_100))


@pytest.mark.parametrize(
    ("steps", "reason", "index"),
    [
        ((_step("x", StepOperation.ADD, ("rent", "nothing"), "780"),), "unknown_operand", 0),
        # A step reads only the inputs and the steps before it.
        (
            (
                _step("x", StepOperation.ADD, ("rent", "y"), "780"),
                _step("y", StepOperation.ADD, ("rent", "subtenant"), "1080"),
            ),
            "unknown_operand",
            0,
        ),
        ((_step("rent", StepOperation.ADD, ("rent", "subtenant"), "1080"),), "duplicate_name", 0),
        ((_step("x", StepOperation.DIVIDE, ("rent", "zero"), "0"),), "division_by_zero", 0),
    ],
)
def test_working_that_cant_be_followed_is_refused(
    steps: tuple[EstimateStep, ...], reason: str, index: int
) -> None:
    inputs = (_rent(), _message("300"), _message("0", name="zero", unit=QuantityUnit.NUMBER))
    with pytest.raises(WorkingError) as refused:
        check_working(inputs, steps, Money(cents=0))
    assert (refused.value.reason, refused.value.step) == (WorkingRefusal(reason), index)


def test_two_inputs_of_one_name_are_refused() -> None:
    with pytest.raises(WorkingError) as refused:
        check_working((_rent(), _rent()), (), Money(cents=0))
    assert refused.value.reason is WorkingRefusal.DUPLICATE_NAME
    assert refused.value.step is None


@pytest.mark.parametrize(
    ("operation", "operands", "extra"),
    [
        (StepOperation.SUBTRACT, ("rent",), {}),
        (StepOperation.DIVIDE, ("rent", "subtenant", "rent"), {}),
        (StepOperation.ADD, ("rent",), {}),
        (StepOperation.ROUND, ("rent", "subtenant"), {"places": 0}),
        (StepOperation.ROUND, ("rent",), {}),
        (StepOperation.ROUND, ("rent",), {"places": 3}),
        (StepOperation.ADD, ("rent", "subtenant"), {"places": 2}),
        (StepOperation.ADD, ("rent", "subtenant"), {"unit": QuantityUnit.PERCENT}),
    ],
)
def test_a_step_takes_its_operations_operands(
    operation: StepOperation, operands: tuple[str, ...], extra: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        _step("x", operation, operands, "1", **extra)


@pytest.mark.parametrize("value", [37.21, True, float("nan"), "1e400", "0.1234567"])
def test_a_quantity_is_an_exact_decimal(value: object) -> None:
    with pytest.raises(ValidationError):
        EstimateInput(
            name="x",
            value=value,  # type: ignore[arg-type]
            unit=QuantityUnit.NUMBER,
            source=EstimateMessageSource(message_id=new_id()),
        )


def test_quantities_round_trip_through_json_as_strings() -> None:
    estimate = _estimate()
    dumped = estimate.model_dump(mode="json")
    assert dumped["inputs"][0]["value"] == "780"
    assert Estimate.model_validate(dumped) == estimate


# --- what an estimate says and cites -------------------------------------------------------------


def test_an_estimate_says_what_it_estimates_without_digits() -> None:
    with pytest.raises(ValidationError, match="digit"):
        _estimate(subject=(TextRun(text="Vuokra 12 kuukaudelta"),))
    with pytest.raises(ValidationError):
        _estimate(subject=())


def test_an_inputs_and_a_steps_label_are_text_without_digits() -> None:
    # Task 11.10a: shown in place of the identifier; none in an estimate stored before it.
    assert _estimate().inputs[0].label is None
    labelled = EstimateInput(
        name="rent",
        label=TextRun(text="TEST Vuokra"),
        value=Decimal("780.00"),
        unit=QuantityUnit.EUR_PER_MONTH,
        source=EstimateMessageSource(message_id=new_id()),
    )
    assert labelled.label == TextRun(text="TEST Vuokra")
    with pytest.raises(ValidationError, match="digit"):
        EstimateStep(
            name="rise",
            label=TextRun(text="TEST Nousu 2027"),
            operation=StepOperation.SUBTRACT,
            operands=("new_rent", "rent"),
            result=Decimal("70.00"),
        )


def test_an_estimate_needs_inputs_and_working() -> None:
    with pytest.raises(ValidationError):
        _estimate(inputs=())
    with pytest.raises(ValidationError):
        _estimate(steps=())


def test_every_kind_of_source_is_accepted() -> None:
    parameter = EstimateParameterSource(
        name="housing_allowance.max_costs.group_1.persons_1",
        value=Decimal(563),
        unit=ParameterUnit.EUR,
        valid_from=date(2026, 1, 1),
        valid_to=date(2027, 1, 1),
        source=ExternalParameterSource(
            title="TEST Kela",
            url="https://example.org/test",
            published=date(2026, 9, 26),
            read_on=date(2026, 11, 10),
            snapshot="kela/test.txt",
        ),
    )
    sources = [
        EstimateCaseSource(object=ObjectRef(type=ObjectType.DECISION, id=new_id()), field="amount"),
        parameter,
        EstimateSectionSource(section_version_id=new_id()),
        EstimateMessageSource(message_id=new_id()),
        EstimateSimulationSource(simulation_id=new_id(), slot="simulation.total_difference"),
    ]
    for source in sources:
        item = EstimateInput(name="x", value=Decimal(563), unit=QuantityUnit.EUR, source=source)
        assert item.source == source


def test_a_parameter_input_has_the_parameters_value() -> None:
    parameter = EstimateParameterSource(
        name="housing_allowance.basic_share",
        value=Decimal(70),
        unit=ParameterUnit.PERCENT,
        valid_from=date(2026, 1, 1),
        source={"kind": "corpus", "section_version_id": str(new_id())},
    )
    EstimateInput(name="share", value=Decimal("70.00"), unit=QuantityUnit.PERCENT, source=parameter)
    with pytest.raises(ValidationError, match="parameter"):
        EstimateInput(name="share", value=Decimal(80), unit=QuantityUnit.PERCENT, source=parameter)


# --- simulations ---------------------------------------------------------------------------------


def test_a_simulation_is_a_catalog_type_with_its_inputs_or_free_changes() -> None:
    catalog = SIMULATION.validate_python(
        {
            "kind": "catalog",
            "id": str(new_id()),
            "type": "take_job",
            "inputs": {"gross_monthly_pay": {"cents": 160_000}, "start_month": "2026-11-01"},
            "result": {"type": "take_job", "months": []},
        }
    )
    assert isinstance(catalog, CatalogSimulation) and catalog.type is ScenarioType.TAKE_JOB
    change = FreeChange(
        fact_key="housing.rent_monthly",
        mode=ChangeMode.SET,
        value=MoneyValue(value=Money(cents=95_000)),
        first_month=date(2027, 1, 1),
    )
    changes = SIMULATION.validate_python(
        {
            "kind": "changes",
            "id": str(new_id()),
            "changes": [change.model_dump(mode="json")],
            "result": {"months": []},
        }
    )
    assert isinstance(changes, ChangesSimulation) and changes.changes == (change,)


def test_a_free_form_simulation_has_one_to_eight_changes() -> None:
    change = FreeChange(
        fact_key="household.adults",
        value={"type": "integer", "value": 2},
        first_month=date(2026, 12, 1),
    )
    with pytest.raises(ValidationError):
        ChangesSimulation(id=new_id(), changes=(), result={})
    with pytest.raises(ValidationError):
        ChangesSimulation(id=new_id(), changes=(change,) * 9, result={})


# --- review findings (task 11.3) -----------------------------------------------------------------


def test_a_step_is_checked_at_its_stated_precision() -> None:
    # One third written as 0,334999 would pass to the cent and carry its error forward: 1 004,997
    # for 3 000 x 1/3 = 1 000.
    inputs = (
        _message("1", name="one", unit=QuantityUnit.NUMBER),
        _message("3", name="three", unit=QuantityUnit.NUMBER),
        _message("3000", name="base", unit=QuantityUnit.EUR),
    )
    steps = (
        _step("third", StepOperation.DIVIDE, ("one", "three"), "0.334999"),
        _step("share", StepOperation.MULTIPLY, ("third", "base"), "1004.997"),
    )
    with pytest.raises(WorkingError) as refused:
        check_working(inputs, steps, Money(cents=100_500))
    assert (refused.value.reason, refused.value.step) == (WorkingRefusal.RESULT_MISMATCH, 0)
    # Written to its own precision it passes: 0,333333 x 3 000 = 999,999.
    exact = (
        _step("third", StepOperation.DIVIDE, ("one", "three"), "0.333333"),
        _step("share", StepOperation.MULTIPLY, ("third", "base"), "999.999"),
    )
    check_working(inputs, exact, Money(cents=100_000))


def test_values_beyond_the_working_precision_are_refused_not_raised() -> None:
    inputs = tuple(
        _message("999999999999", name=name, unit=QuantityUnit.NUMBER) for name in ("a", "b", "c")
    )
    steps = (_step("product", StepOperation.MULTIPLY, ("a", "b", "c"), "1"),)
    with pytest.raises(WorkingError) as refused:
        check_working(inputs, steps, Money(cents=100))
    assert refused.value.reason is WorkingRefusal.OUT_OF_RANGE
    with pytest.raises(ValidationError, match="out_of_range"):
        _estimate(inputs=inputs, steps=steps, amount=Money(cents=100))


def _parameter(unit: ParameterUnit, value: str) -> EstimateParameterSource:
    return EstimateParameterSource(
        name="housing_allowance.basic_share",
        value=Decimal(value),
        unit=unit,
        valid_from=date(2026, 1, 1),
        source={"kind": "corpus", "section_version_id": str(new_id())},
    )


@pytest.mark.parametrize(
    ("unit", "kept", "refused"),
    [
        (ParameterUnit.PERCENT, [QuantityUnit.PERCENT], [QuantityUnit.NUMBER, QuantityUnit.EUR]),
        (ParameterUnit.DAYS, [QuantityUnit.DAYS], [QuantityUnit.NUMBER, QuantityUnit.MONTHS]),
        (
            ParameterUnit.EUR,
            [QuantityUnit.EUR, QuantityUnit.EUR_PER_MONTH, QuantityUnit.EUR_PER_DAY],
            [QuantityUnit.PERCENT, QuantityUnit.NUMBER],
        ),
    ],
)
def test_a_parameter_input_has_the_parameters_unit(
    unit: ParameterUnit, kept: list[QuantityUnit], refused: list[QuantityUnit]
) -> None:
    source = _parameter(unit, "70")
    for item in kept:
        EstimateInput(name="share", value=Decimal(70), unit=item, source=source)
    for item in refused:
        with pytest.raises(ValidationError, match="unit"):
            EstimateInput(name="share", value=Decimal(70), unit=item, source=source)


@pytest.mark.parametrize("unit", [QuantityUnit.DAYS, QuantityUnit.NUMBER, QuantityUnit.PERSONS])
def test_the_last_step_is_money(unit: QuantityUnit) -> None:
    with pytest.raises(ValidationError, match="money"):
        _estimate(
            steps=(
                _step("own_share", StepOperation.SUBTRACT, ("rent", "subtenant"), "480", unit=unit),
            )
        )
    _estimate(
        steps=(
            _step(
                "own_share",
                StepOperation.SUBTRACT,
                ("rent", "subtenant"),
                "480",
                unit=QuantityUnit.EUR_PER_MONTH,
            ),
        )
    )
