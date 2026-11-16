"""What a What if answer holds besides its claims (ADR-0033, task 11.3): the simulations the
scenario engine computed, and the AI estimates a model computed where no engine covers an amount.

Both are stored in the chat message and nowhere else: an estimate never becomes a fact, a benefit,
a deadline or a scenario, and no engine reads one.

- A simulation is the scenario engine's result, for a catalog type with the inputs the What if form
  takes (so the answer can open the form with them, D7), or for free-form changes (task 11.2;
  these can't be saved). The result is held as the engine dumps it (`ScenarioResult.to_json()` or
  `ChangesResult.to_json()`), as a saved scenario holds its result: the engines import the domain,
  not the reverse.
- An estimate is an amount of money: what it estimates (text without digits), its inputs, each with
  one source, its working as steps over those inputs, and its assumptions. Its type refuses
  working that doesn't recompute to the stated results and amount, to the cent (`check_working`).
  Whether each input is found in its source is checked where the sources are at hand (task 11.5).
"""

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, Overflow, localcontext
from enum import StrEnum
from typing import Annotated, Final, Literal, Self
from uuid import UUID

from pydantic import BeforeValidator, Field, JsonValue, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.claims import SlotName, TextRun
from raindeer.domain.corpus import ParameterName, ParameterSource, ParameterUnit
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.refs import ObjectRef
from raindeer.domain.scenarios import MAX_FREE_CHANGES, FreeChange
from raindeer.domain.values import Code, Money

MAX_ESTIMATE_INPUTS: Final = 12
MAX_ESTIMATE_STEPS: Final = 12
MAX_STEP_OPERANDS: Final = 8
# A spec has a handful of inputs; the limit only bounds what a simulation can carry.
_MAX_SIMULATION_INPUTS = 32

_CENT = Decimal("0.01")
_HUNDRED = Decimal(100)
# Digits the working is computed with: far more than any amount or rate needs.
_PRECISION = 34


# --- Simulations ---------------------------------------------------------------------------------


class CatalogSimulation(DomainModel):
    """A catalog type's scenario as `POST /v1/scenarios/preview` computes it."""

    kind: Literal["catalog"] = "catalog"
    id: UUID
    type: ScenarioType
    # As the What if form sends them (`ScenarioRequest.inputs` in JSON: money in cents, months as
    # ISO dates), as a saved scenario holds them.
    inputs: Annotated[dict[Code, JsonValue], Field(max_length=_MAX_SIMULATION_INPUTS)]
    # `ScenarioResult.to_json()`.
    result: dict[str, JsonValue]


class ChangesSimulation(DomainModel):
    """Free-form changes as `check_free_changes` accepted them, run by `run_changes`."""

    kind: Literal["changes"] = "changes"
    id: UUID
    changes: Annotated[tuple[FreeChange, ...], Field(min_length=1, max_length=MAX_FREE_CHANGES)]
    # `ChangesResult.to_json()`.
    result: dict[str, JsonValue]


Simulation = Annotated[CatalogSimulation | ChangesSimulation, Field(discriminator="kind")]


# --- Estimates -----------------------------------------------------------------------------------


class EstimateUnit(StrEnum):
    """What an estimate's amount is: euros, or euros a month (D4: money only)."""

    EUR = "eur"
    EUR_PER_MONTH = "eur_per_month"


class QuantityUnit(StrEnum):
    """What an input or a step's result counts. `percent` is per cent: the working reads 50 as
    0,5, so a rate is written as its source writes it."""

    EUR = "eur"
    EUR_PER_MONTH = "eur_per_month"
    EUR_PER_DAY = "eur_per_day"
    DAYS = "days"
    MONTHS = "months"
    PERSONS = "persons"
    PERCENT = "percent"
    NUMBER = "number"


def _not_float(value: object) -> object:
    # A float is already inexact; a model's numbers come as strings or integers (task 11.2).
    if isinstance(value, float | bool):
        raise ValueError("a quantity is a decimal string or an integer, not a float")
    return value


# An exact number: `Decimal`, serialised as a string.
Quantity = Annotated[
    Decimal,
    BeforeValidator(_not_float),
    Field(allow_inf_nan=False, max_digits=18, decimal_places=6),
]


class EstimateCaseSource(DomainModel):
    """A value of the case file: a fact's value, or the named field of another object."""

    type: Literal["case"] = "case"
    object: ObjectRef
    field: Identifier | None = None


class EstimateParameterSource(DomainModel):
    """A reviewed parameter as the run read it, with the source it is written in."""

    type: Literal["parameter"] = "parameter"
    name: ParameterName
    value: Decimal
    unit: ParameterUnit
    valid_from: date
    valid_to: date | None = None
    source: ParameterSource


class EstimateSectionSource(DomainModel):
    """A number quoted in a section version the run retrieved."""

    type: Literal["section_version"] = "section_version"
    section_version_id: UUID


class EstimateMessageSource(DomainModel):
    """A number the person wrote in one of their messages in the thread."""

    type: Literal["message"] = "message"
    message_id: UUID


class EstimateSimulationSource(DomainModel):
    """A value of a simulation the same answer holds, named by its slot, e.g.
    `simulation.m1.housing_allowance.scenario`."""

    type: Literal["simulation"] = "simulation"
    simulation_id: UUID
    slot: SlotName


EstimateSource = Annotated[
    EstimateCaseSource
    | EstimateParameterSource
    | EstimateSectionSource
    | EstimateMessageSource
    | EstimateSimulationSource,
    Field(discriminator="type"),
]


_MONEY_UNITS = frozenset({QuantityUnit.EUR, QuantityUnit.EUR_PER_MONTH, QuantityUnit.EUR_PER_DAY})
# The units an input may read a parameter of each unit as.
_PARAMETER_UNITS: dict[ParameterUnit, frozenset[QuantityUnit]] = {
    ParameterUnit.EUR: _MONEY_UNITS,
    ParameterUnit.PERCENT: frozenset({QuantityUnit.PERCENT}),
    ParameterUnit.DAYS: frozenset({QuantityUnit.DAYS}),
}


class EstimateInput(DomainModel):
    name: Identifier
    # The input named in the person's language, shown in place of `name` (task 11.10a); None in
    # an estimate stored before it.
    label: TextRun | None = None
    value: Quantity
    unit: QuantityUnit
    source: EstimateSource

    @model_validator(mode="after")
    def _a_parameters_value(self) -> Self:
        source = self.source
        if isinstance(source, EstimateParameterSource):
            if self.value != source.value:
                raise ValueError("an input from a parameter has the parameter's value")
            # A per cent read as a plain number would count 70 for 0,70.
            if self.unit not in _PARAMETER_UNITS[source.unit]:
                raise ValueError("an input from a parameter has the parameter's unit")
        return self


class StepOperation(StrEnum):
    ADD = "add"
    SUBTRACT = "subtract"
    MULTIPLY = "multiply"
    DIVIDE = "divide"
    MINIMUM = "minimum"
    MAXIMUM = "maximum"
    # Halves up, to `places` decimals (0 to 2), as the rules round (ADR-0028).
    ROUND = "round"


_BINARY = {StepOperation.SUBTRACT, StepOperation.DIVIDE}


class EstimateStep(DomainModel):
    """One line of the working: an operation over inputs and earlier steps, named, and the result
    the model states for it."""

    name: Identifier
    # As an input's label (task 11.10a).
    label: TextRun | None = None
    operation: StepOperation
    operands: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MAX_STEP_OPERANDS)]
    places: Annotated[int, Field(ge=0, le=2)] | None = None
    result: Quantity
    # A label for the result; a per cent is an input's unit only.
    unit: QuantityUnit | None = None

    @model_validator(mode="after")
    def _operands_fit_the_operation(self) -> Self:
        count = len(self.operands)
        if self.operation is StepOperation.ROUND:
            if count != 1 or self.places is None:
                raise ValueError("round takes one operand and its places")
        elif self.places is not None:
            raise ValueError("only round takes places")
        elif self.operation in _BINARY and count != 2:
            raise ValueError(f"{self.operation} takes two operands")
        elif count < 2:
            raise ValueError(f"{self.operation} takes two operands or more")
        if self.unit is QuantityUnit.PERCENT:
            raise ValueError("a step's result is not a per cent")
        return self


class WorkingRefusal(StrEnum):
    DUPLICATE_NAME = "duplicate_name"
    UNKNOWN_OPERAND = "unknown_operand"
    DIVISION_BY_ZERO = "division_by_zero"
    RESULT_MISMATCH = "result_mismatch"
    AMOUNT_MISMATCH = "amount_mismatch"
    # A value beyond the digits the working is computed with.
    OUT_OF_RANGE = "out_of_range"


class WorkingError(ValueError):
    """Working refused. `step`: the step's place, from 0; None for the inputs or the amount. The
    message reads `steps[1]: result_mismatch`."""

    def __init__(self, reason: WorkingRefusal, step: int | None = None) -> None:
        where = "working" if step is None else f"steps[{step}]"
        super().__init__(f"{where}: {reason.value}")
        self.reason = reason
        self.step = step


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _matches(computed: Decimal, stated: Decimal) -> bool:
    """Equal at the stated result's own precision, never coarser than the cent: a ratio written
    as 0,334999 is checked to six places, so its error can't carry into later steps."""
    exponent = stated.as_tuple().exponent
    assert isinstance(exponent, int)  # a Quantity is finite
    unit = Decimal(1).scaleb(min(exponent, -2))
    rounded = computed.quantize(unit, rounding=ROUND_HALF_UP)
    return rounded == stated.quantize(unit, rounding=ROUND_HALF_UP)


def _apply(step: EstimateStep, values: Sequence[Decimal], index: int) -> Decimal:
    match step.operation:
        case StepOperation.ADD:
            return sum(values, Decimal(0))
        case StepOperation.SUBTRACT:
            return values[0] - values[1]
        case StepOperation.MULTIPLY:
            product = Decimal(1)
            for value in values:
                product *= value
            return product
        case StepOperation.DIVIDE:
            if values[1] == 0:
                raise WorkingError(WorkingRefusal.DIVISION_BY_ZERO, index)
            return values[0] / values[1]
        case StepOperation.MINIMUM:
            return min(values)
        case StepOperation.MAXIMUM:
            return max(values)
        case StepOperation.ROUND:
            assert step.places is not None  # held by the step's validator
            return values[0].quantize(Decimal(1).scaleb(-step.places), rounding=ROUND_HALF_UP)


def recompute(
    inputs: Sequence[EstimateInput], steps: Sequence[EstimateStep]
) -> tuple[Decimal, ...]:
    """Each step's result computed from its operands: the inputs' values (a per cent as a ratio)
    and the earlier steps' stated results, so every line is checked as it is shown. Raises
    WorkingError for a name used twice, an operand that names no input or earlier step, a
    division by zero, or a value beyond the working's precision."""
    with localcontext(prec=_PRECISION):
        try:
            return _recompute(inputs, steps)
        except (InvalidOperation, Overflow):
            raise WorkingError(WorkingRefusal.OUT_OF_RANGE) from None


def _recompute(
    inputs: Sequence[EstimateInput], steps: Sequence[EstimateStep]
) -> tuple[Decimal, ...]:
    known: dict[str, Decimal] = {}
    for item in inputs:
        if item.name in known:
            raise WorkingError(WorkingRefusal.DUPLICATE_NAME)
        percent = item.unit is QuantityUnit.PERCENT
        known[item.name] = item.value / _HUNDRED if percent else item.value
    computed: list[Decimal] = []
    for index, step in enumerate(steps):
        if step.name in known:
            raise WorkingError(WorkingRefusal.DUPLICATE_NAME, index)
        if any(operand not in known for operand in step.operands):
            raise WorkingError(WorkingRefusal.UNKNOWN_OPERAND, index)
        computed.append(_apply(step, [known[o] for o in step.operands], index))
        known[step.name] = step.result
    return tuple(computed)


def check_working(
    inputs: Sequence[EstimateInput], steps: Sequence[EstimateStep], amount: Money
) -> None:
    """Raise WorkingError unless every step recomputes to its stated result, at that result's
    own precision and at least to the cent (halves up), and the last step's result is `amount`
    to the cent."""
    computed = recompute(inputs, steps)
    with localcontext(prec=_PRECISION):
        try:
            for index, (step, value) in enumerate(zip(steps, computed, strict=True)):
                if not _matches(value, step.result):
                    raise WorkingError(WorkingRefusal.RESULT_MISMATCH, index)
            if steps and _cents(steps[-1].result) != Decimal(amount.cents) / _HUNDRED:
                raise WorkingError(WorkingRefusal.AMOUNT_MISMATCH)
        except (InvalidOperation, Overflow):
            raise WorkingError(WorkingRefusal.OUT_OF_RANGE) from None


class Estimate(DomainModel):
    """An amount a model computed where no engine covers it (ADR-0033): shown as an AI estimate
    (provenance `ai_estimate`) with its working and sources, never stored as a fact."""

    id: UUID
    # What it is an estimate of.
    subject: Annotated[tuple[TextRun, ...], Field(min_length=1, max_length=4)]
    unit: EstimateUnit
    amount: Money
    inputs: Annotated[
        tuple[EstimateInput, ...], Field(min_length=1, max_length=MAX_ESTIMATE_INPUTS)
    ]
    steps: Annotated[tuple[EstimateStep, ...], Field(min_length=1, max_length=MAX_ESTIMATE_STEPS)]
    # One sentence each, without digits.
    assumptions: Annotated[tuple[TextRun, ...], Field(max_length=6)] = ()

    @model_validator(mode="after")
    def _working_recomputes(self) -> Self:
        # The last step's result becomes the amount in euros.
        if self.steps[-1].unit not in (None, *_MONEY_UNITS):
            raise ValueError("the last step's result is money")
        check_working(self.inputs, self.steps, self.amount)
        return self

    def simulation_ids(self) -> set[UUID]:
        """The simulations its inputs read."""
        return {
            item.source.simulation_id
            for item in self.inputs
            if isinstance(item.source, EstimateSimulationSource)
        }
