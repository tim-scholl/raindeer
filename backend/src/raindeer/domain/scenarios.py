"""Scenario specs: what the What if view asks, which facts the answers change and what follows
(ADR-0029, task 6.9).

A spec is read from `docs/catalog/scenarios/<type>.yaml` by `raindeer.scenarios.catalog`, which
also checks it against the fact key registry and the corpus registry. Here are the models, the
checks of a scenario's inputs against the spec's limits, and `resolve_changes`, which turns
checked inputs into the fact changes the spec states. The scenario engine (task 6.10) applies
those changes to the baseline's months; confirming a life event (task 6.11) writes them as facts.

Free-form changes (ADR-0033, task 11.2): the What if assistant states changes directly, without a
spec. `check_free_changes` takes them as a tool sends them and gives `FreeChange`s, or refuses one
with a `ChangeRefusal` naming its index and field; the limits per fact key (`ChangeLimit`) are
the widest the catalog specs allow (`widest_range`), put together by the engine
(`engines.scenarios.free_change_limits`), which then runs them (`run_changes`).

Money inputs are euros as whole numbers or `Decimal`s with at most two decimals, held as `Money`
(cents); a float is refused. A month is the first day of a calendar month.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, StrictBool, StrictInt, StringConstraints, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import SectionKey, StatuteId
from raindeer.domain.fact_keys import fact_key
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.values import (
    BooleanValue,
    Code,
    CodeValue,
    FactValue,
    FactValueType,
    IntegerValue,
    Money,
    MoneyValue,
)

# Months a scenario computes, from the current month (ADR-0029, D21).
SCENARIO_MONTHS = 6
# A change starts in the current month or one of this many months after it (D21).
MAX_START_OFFSET = 3

_NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# A fact key as written in a spec; the loader checks it against the registry.
_FactKey = Annotated[str, StringConstraints(pattern=r"^[a-z]+\.[a-z][a-z0-9_]*$")]


class InputKind(StrEnum):
    MONEY = "money"
    MONTH = "month"
    INTEGER = "integer"
    CHOICE = "choice"
    BOOLEAN = "boolean"
    MUNICIPALITY = "municipality"


class WhatChangesKind(StrEnum):
    """`calculated`: a number or a comparison the engine works out (its trace sources it);
    `your_action`: something the user does, with its legal source; `reminder`: something the user
    should know, with its legal source."""

    CALCULATED = "calculated"
    YOUR_ACTION = "your_action"
    REMINDER = "reminder"


class ChangeMode(StrEnum):
    """`set`: the month's value becomes the change's value; `add`: it is added to the value the
    household has (a second job beside the first)."""

    SET = "set"
    ADD = "add"


class ScenarioInputError(ValueError):
    """An input that is missing, unknown or outside the spec's limits; names the input."""

    def __init__(self, input_name: str, reason: str) -> None:
        super().__init__(f"{input_name}: {reason}")
        self.input_name = input_name
        self.reason = reason


class InputSpec(DomainModel):
    """One question of the What if form. The limits depend on the kind: `minimum` and `maximum`
    (euros, persons) for `money` and `integer`, `min_offset` and `max_offset` (months from the
    current month) for `month`, `codes` for `choice`, none for `boolean` and `municipality`."""

    name: Code
    kind: InputKind
    required: bool = True
    # The fact whose current value fills the form in; None: no default.
    default_from: _FactKey | None = None
    minimum: StrictInt | None = None
    maximum: StrictInt | None = None
    min_offset: StrictInt | None = None
    max_offset: StrictInt | None = None
    codes: tuple[Code, ...] | None = None

    @model_validator(mode="after")
    def _limits_fit_the_kind(self) -> Self:
        limits = {
            "minimum": self.minimum,
            "maximum": self.maximum,
            "min_offset": self.min_offset,
            "max_offset": self.max_offset,
            "codes": self.codes,
        }
        allowed = {
            InputKind.MONEY: {"minimum", "maximum"},
            InputKind.INTEGER: {"minimum", "maximum"},
            InputKind.MONTH: {"min_offset", "max_offset"},
            InputKind.CHOICE: {"codes"},
            InputKind.BOOLEAN: set(),
            InputKind.MUNICIPALITY: set(),
        }[self.kind]
        stray = sorted(
            name for name, value in limits.items() if value is not None and name not in allowed
        )
        if stray:
            raise ValueError(f"{self.name}: {stray} don't go with {self.kind}")
        missing = sorted(name for name in allowed if limits[name] is None)
        if missing:
            raise ValueError(f"{self.name}: {self.kind} needs {missing}")
        if (
            self.minimum is not None
            and self.maximum is not None
            and not (0 <= self.minimum <= self.maximum)
        ):
            raise ValueError(f"{self.name}: limits run from 0 up, minimum to maximum")
        if (
            self.min_offset is not None
            and self.max_offset is not None
            and not 0 <= self.min_offset <= self.max_offset <= MAX_START_OFFSET
        ):
            raise ValueError(
                f"{self.name}: a month is {MAX_START_OFFSET} months ahead at most, "
                "min_offset to max_offset"
            )
        if self.codes is not None and (
            len(self.codes) < 2 or len(set(self.codes)) != len(self.codes)
        ):
            raise ValueError(f"{self.name}: a choice has two or more different codes")
        return self


class Condition(DomainModel):
    """When an item applies; every part given must hold. `benefits`: the household has a benefit
    with one of these codes; `input` and `equals`: the input has this value."""

    benefits: tuple[BenefitCode, ...] = ()
    input: Code | None = None
    equals: StrictBool | Code | None = None

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        if (self.input is None) != (self.equals is None):
            raise ValueError("input and equals go together")
        if not self.benefits and self.input is None:
            raise ValueError("a condition names benefits or an input")
        return self


class ValueSpec(DomainModel):
    """A value a change sets: an input as it is, an input mapped through `map` (a choice's code to
    a code or a number of months), or a constant (euros for money)."""

    input: Code | None = None
    map: dict[Code, StrictInt | Code] | None = None
    constant: StrictInt | StrictBool | Code | None = None

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.input is None) == (self.constant is None):
            raise ValueError("a value is an input or a constant, not both or neither")
        if self.map is not None and self.input is None:
            raise ValueError("map goes with input")
        return self


class MonthRef(DomainModel):
    """A month input, and how many months after it the change starts."""

    input: Code
    offset: int = Field(default=0, ge=0, le=SCENARIO_MONTHS)


class Restore(DomainModel):
    """After its months, a periodic change gives the next month back the value the rules read
    before it (a job of a set duration: the income before the job), so the confirmed facts don't
    carry the change on (D17); not when `unless` holds (until further notice)."""

    unless: Condition | None = None


class Change(DomainModel):
    """One fact the scenario sets. `months` is for how many months a periodic fact holds; a fact
    that isn't periodic holds from the start month until changed."""

    fact_key: _FactKey
    mode: ChangeMode = ChangeMode.SET
    value: ValueSpec
    from_month: MonthRef
    months: ValueSpec | None = None
    when: Condition | None = None
    restore_after: Restore | None = None


class QuoteTexts(DomainModel):
    fi: _NonEmpty
    sv: _NonEmpty


class Source(DomainModel):
    """A corpus section, with words of it in Finnish and Swedish for the reviewer and for the
    check against the corpus."""

    statute: StatuteId
    section: SectionKey
    quote: QuoteTexts


class WhatChangesItem(DomainModel):
    code: Code
    kind: WhatChangesKind
    when: Condition | None = None
    source: Source | None = None
    # Working text for the i18n files; not served.
    text_en: _NonEmpty

    @model_validator(mode="after")
    def _action_and_reminder_cite_a_source(self) -> Self:
        if self.kind is not WhatChangesKind.CALCULATED and self.source is None:
            raise ValueError(f"{self.code}: a {self.kind} item cites a corpus section")
        return self


class Obligation(DomainModel):
    """A recurring duty a confirmed life event creates; needs a legal source (ADR-0019)."""

    code: Code
    source: Source


class OnConfirm(DomainModel):
    """The facts a confirmed scenario creates (the fact keys of `changes`, provenance `user`)
    and any obligations."""

    facts: tuple[_FactKey, ...]
    obligations: tuple[Obligation, ...] = ()


class ExpectedChange(DomainModel):
    """What resolving the case's inputs must give; money in euros."""

    fact_key: _FactKey
    mode: ChangeMode
    value: StrictInt | StrictBool | Code
    first_month: date
    months: int | None = None
    restore_month: date | None = None


class GoldenCase(DomainModel):
    name: Code
    current_month: date
    inputs: dict[Code, date | StrictBool | StrictInt | Code]
    changes: tuple[ExpectedChange, ...] = Field(min_length=1)


class ScenarioSpec(DomainModel):
    type: ScenarioType
    version: int = Field(ge=1)
    # Working text for the reviewer.
    description: _NonEmpty
    inputs: tuple[InputSpec, ...] = Field(min_length=1)
    changes: tuple[Change, ...] = Field(min_length=1)
    what_changes: tuple[WhatChangesItem, ...] = Field(min_length=1)
    on_confirm: OnConfirm
    golden_cases: tuple[GoldenCase, ...] = Field(min_length=2)

    def input(self, name: str) -> InputSpec:
        for found in self.inputs:
            if found.name == name:
                return found
        raise KeyError(name)


# --- Checking inputs -----------------------------------------------------------------------------

type InputScalar = Money | int | bool | str | date


def _is_first_of_month(value: object) -> bool:
    # A datetime is a date too, but a month input is a day.
    return isinstance(value, date) and not isinstance(value, datetime) and value.day == 1


def _need[T](value: T | None, what: str) -> T:
    """`value`, or an error for a spec that doesn't hold together (the loader refuses those)."""
    if value is None:
        raise ValueError(f"inconsistent spec: {what}")
    return value


def _whole_number(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"inconsistent spec: {what} is not a whole number")
    return value


def month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def add_months(month: date, count: int) -> date:
    """The first day of the month `count` months after `month`."""
    index = month_index(month) + count
    return date(index // 12, index % 12 + 1, 1)


def _money(name: str, value: object, spec: InputSpec) -> Money:
    if isinstance(value, bool) or not isinstance(value, int | Decimal | Money):
        raise ScenarioInputError(name, "an amount in euros")
    if isinstance(value, Money):
        cents = value.cents
    else:
        scaled = Decimal(value) * 100
        if not scaled.is_finite():
            raise ScenarioInputError(name, "an amount in euros")
        if scaled != scaled.to_integral_value():
            raise ScenarioInputError(name, "an amount in whole cents")
        cents = int(scaled)
    low, high = _need(spec.minimum, "minimum"), _need(spec.maximum, "maximum")
    if not low * 100 <= cents <= high * 100:
        raise ScenarioInputError(name, f"between {low} and {high} euros")
    return Money(cents=cents)


def _checked(spec: InputSpec, value: object, current_month: date) -> InputScalar:
    name = spec.name
    match spec.kind:
        case InputKind.MONEY:
            return _money(name, value, spec)
        case InputKind.INTEGER:
            low, high = _need(spec.minimum, "minimum"), _need(spec.maximum, "maximum")
            if isinstance(value, bool) or not isinstance(value, int):
                raise ScenarioInputError(name, "a whole number")
            if not low <= value <= high:
                raise ScenarioInputError(name, f"between {low} and {high}")
            return value
        case InputKind.MONTH:
            low = _need(spec.min_offset, "min_offset")
            high = _need(spec.max_offset, "max_offset")
            if not isinstance(value, date) or not _is_first_of_month(value):
                raise ScenarioInputError(name, "the first day of a month")
            offset = month_index(value) - month_index(current_month)
            if not low <= offset <= high:
                raise ScenarioInputError(
                    name, f"from {low} to {high} months after the current month"
                )
            return value
        case InputKind.CHOICE:
            if not isinstance(value, str) or value not in (spec.codes or ()):
                raise ScenarioInputError(name, f"one of {', '.join(spec.codes or ())}")
            return value
        case InputKind.BOOLEAN:
            if not isinstance(value, bool):
                raise ScenarioInputError(name, "true or false")
            return value
        case InputKind.MUNICIPALITY:
            # Whether the number is a municipality is the reference table's to say (task 6.10).
            if not isinstance(value, str) or len(value) != 3 or not value.isdigit():
                raise ScenarioInputError(name, "a three-digit municipality number")
            return value


def check_inputs(
    spec: ScenarioSpec, given: Mapping[str, object], current_month: date
) -> dict[str, InputScalar]:
    """The inputs as typed values, or `ScenarioInputError` naming the first one that is unknown,
    missing or outside the limits. `current_month` is the first day of the current month."""
    known = {i.name for i in spec.inputs}
    for name in given:
        if name not in known:
            raise ScenarioInputError(name, "not an input of this scenario")
    checked: dict[str, InputScalar] = {}
    for input_spec in spec.inputs:
        value = given.get(input_spec.name)
        if value is None:
            if input_spec.required:
                raise ScenarioInputError(input_spec.name, "required")
            continue
        checked[input_spec.name] = _checked(input_spec, value, current_month)
    return checked


# --- Resolving the changes -----------------------------------------------------------------------


class ResolvedChange(DomainModel):
    """A fact the scenario sets, from `first_month` for `months` months (None: until changed).
    `restore_month`: the month after, which gets back the value from before the change."""

    fact_key: str
    mode: ChangeMode
    value: FactValue
    first_month: date
    months: int | None = None
    restore_month: date | None = None


def _applies(condition: Condition | None, inputs: Mapping[str, InputScalar]) -> bool:
    return (
        condition is None
        or condition.input is None
        or inputs.get(condition.input) == condition.equals
    )


def _scalar(spec: ValueSpec, inputs: Mapping[str, InputScalar]) -> InputScalar:
    if spec.constant is not None:
        return spec.constant
    value = inputs[_need(spec.input, "a value is an input or a constant")]
    if spec.map is None:
        return value
    if not isinstance(value, str):
        raise ValueError("inconsistent spec: a map takes a choice")
    return spec.map[value]


def scalar_fact_value(key: str, scalar: InputScalar) -> FactValue:
    """A scalar of a spec or of checked inputs as the fact key's value; whole euros for money."""
    match fact_key(key).value_type:
        case FactValueType.MONEY:
            if isinstance(scalar, Money):
                return MoneyValue(value=scalar)
            return MoneyValue(value=Money(cents=_whole_number(scalar, key) * 100))
        case FactValueType.INTEGER:
            return IntegerValue(value=_whole_number(scalar, key))
        case FactValueType.BOOLEAN:
            if not isinstance(scalar, bool):
                raise ValueError(f"inconsistent spec: {key} takes true or false")
            return BooleanValue(value=scalar)
        case _:
            if not isinstance(scalar, str):
                raise ValueError(f"inconsistent spec: {key} takes a code")
            return CodeValue(value=scalar)


def resolve_changes(
    spec: ScenarioSpec, inputs: Mapping[str, InputScalar]
) -> tuple[ResolvedChange, ...]:
    """The spec's changes that apply to these checked inputs, in the spec's order."""
    resolved: list[ResolvedChange] = []
    for change in spec.changes:
        if not _applies(change.when, inputs):
            continue
        start = inputs[change.from_month.input]
        if not isinstance(start, date):
            raise ValueError("inconsistent spec: from_month names a month input")
        first = add_months(start, change.from_month.offset)
        months = None
        if change.months is not None:
            months = _whole_number(_scalar(change.months, inputs), "months")
        restore = None
        after = change.restore_after
        unless = None if after is None else after.unless
        if months is not None and after is not None and not (unless and _applies(unless, inputs)):
            restore = add_months(first, months)
        resolved.append(
            ResolvedChange(
                fact_key=change.fact_key,
                mode=change.mode,
                value=scalar_fact_value(change.fact_key, _scalar(change.value, inputs)),
                first_month=first,
                months=months,
                restore_month=restore,
            )
        )
    return tuple(resolved)


# --- Free-form changes (ADR-0033, task 11.2) -----------------------------------------------------

# A free-form simulation changes at most this many facts (task 11.2).
MAX_FREE_CHANGES = 8
_FREE_FIELDS = ("fact_key", "mode", "value", "first_month", "months")


class ChangeRefusal(ValueError):
    """A free-form change refused. `index`: its place in the list, from 0 (None: the list as a
    whole, with `field` "changes"); `field`: the field refused ("change" when the change isn't an
    object, an unknown field's own name). The message reads `changes[1].value: <reason>`."""

    def __init__(self, index: int | None, field: str, reason: str) -> None:
        where = "changes" if index is None else f"changes[{index}].{field}"
        super().__init__(f"{where}: {reason}")
        self.index = index
        self.field = field
        self.reason = reason


class ChangeLimit(DomainModel):
    """What a free-form change of one fact key may set: an amount in euros (`money`) or a count
    (`integer`) from `minimum` to `maximum`, or one of `codes` (`choice`; for `municipality` the
    reference tables' municipality numbers). Only amounts and counts can be added to."""

    kind: InputKind
    minimum: StrictInt | None = None
    maximum: StrictInt | None = None
    codes: tuple[Code, ...] | None = None

    @model_validator(mode="after")
    def _limits_fit_the_kind(self) -> Self:
        if self.addable:
            if self.minimum is None or self.maximum is None or self.codes is not None:
                raise ValueError(f"a {self.kind} limit has a minimum and a maximum only")
            if not 0 <= self.minimum <= self.maximum:
                raise ValueError("limits run from 0 up, minimum to maximum")
        elif self.kind in (InputKind.CHOICE, InputKind.MUNICIPALITY):
            if not self.codes or self.minimum is not None or self.maximum is not None:
                raise ValueError(f"a {self.kind} limit has codes only")
        else:
            raise ValueError(f"no free-form change sets a {self.kind}")
        return self

    @property
    def addable(self) -> bool:
        return self.kind in (InputKind.MONEY, InputKind.INTEGER)


class FreeChange(DomainModel):
    """A free-form change as `check_free_changes` accepts it: a fact the engine applies, set or
    added to, from `first_month` (one of the six months shown) for `months` months (None: to the
    last month shown). The engine applies it as a spec's resolved change (`resolved`), without a
    restore month: a free-form simulation isn't confirmed (ADR-0033)."""

    fact_key: str
    mode: ChangeMode = ChangeMode.SET
    value: FactValue
    first_month: date
    months: StrictInt | None = Field(default=None, ge=1, le=SCENARIO_MONTHS)

    def resolved(self) -> ResolvedChange:
        return ResolvedChange(
            fact_key=self.fact_key,
            mode=self.mode,
            value=self.value,
            first_month=self.first_month,
            months=self.months,
        )


def _whole_values(spec: ScenarioSpec, value: ValueSpec, key: str) -> list[int]:
    if value.constant is not None:
        return [_whole_number(value.constant, key)]
    if value.map is not None:
        return [_whole_number(mapped, key) for mapped in value.map.values()]
    item = spec.input(_need(value.input, "a value is an input or a constant"))
    return [_need(item.minimum, "minimum"), _need(item.maximum, "maximum")]


def widest_range(key: str, specs: Iterable[ScenarioSpec]) -> tuple[int, int] | None:
    """The lowest and the highest whole value (euros or persons) any spec's change of an amount
    or a count can set: its constant, the numbers it maps to or its input's limits. None when no
    spec changes the key."""
    values: list[int] = []
    for spec in specs:
        for change in spec.changes:
            if change.fact_key == key:
                values.extend(_whole_values(spec, change.value, key))
    return (min(values), max(values)) if values else None


def _mode(index: int, given: object, limit: ChangeLimit) -> ChangeMode:
    if given is None:
        return ChangeMode.SET
    if not isinstance(given, str) or given not in set(ChangeMode):
        raise ChangeRefusal(index, "mode", "set or add")
    mode = ChangeMode(given)
    if mode is ChangeMode.ADD and not limit.addable:
        raise ChangeRefusal(index, "mode", "only an amount or a count can be added to")
    return mode


def _value(
    index: int, key: str, given: object, limit: ChangeLimit, current_month: date
) -> FactValue:
    if given is None:
        raise ChangeRefusal(index, "value", "required")
    if limit.addable:
        spec = InputSpec(
            name="value", kind=limit.kind, minimum=limit.minimum, maximum=limit.maximum
        )
        try:
            scalar = _checked(spec, given, current_month)
        except ScenarioInputError as error:
            raise ChangeRefusal(index, "value", error.reason) from None
        return scalar_fact_value(key, scalar)
    codes = limit.codes or ()
    if not isinstance(given, str) or given not in codes:
        reason = (
            "a municipality number of the reference tables"
            if limit.kind is InputKind.MUNICIPALITY
            else f"one of {', '.join(codes)}"
        )
        raise ChangeRefusal(index, "value", reason)
    return CodeValue(value=given)


def _first_month(index: int, given: object, current_month: date) -> date:
    if isinstance(given, str):
        try:
            given = date.fromisoformat(given)
        except ValueError:
            raise ChangeRefusal(index, "first_month", "a month as YYYY-MM-01") from None
    if not isinstance(given, date) or isinstance(given, datetime) or given.day != 1:
        raise ChangeRefusal(index, "first_month", "the first day of a month")
    if not 0 <= month_index(given) - month_index(current_month) < SCENARIO_MONTHS:
        raise ChangeRefusal(
            index,
            "first_month",
            f"one of the {SCENARIO_MONTHS} months from {current_month.isoformat()}",
        )
    return given


def _months(index: int, given: object) -> int | None:
    if given is None:
        return None
    if isinstance(given, bool) or not isinstance(given, int) or not 1 <= given <= SCENARIO_MONTHS:
        raise ChangeRefusal(
            index,
            "months",
            f"a whole number from 1 to {SCENARIO_MONTHS}, or none for until the last month shown",
        )
    return given


def _free_change(
    index: int, given: object, limits: Mapping[str, ChangeLimit], current_month: date
) -> FreeChange:
    if not isinstance(given, Mapping):
        raise ChangeRefusal(index, "change", f"an object with {', '.join(_FREE_FIELDS)}")
    for name in given:
        if name not in _FREE_FIELDS:
            raise ChangeRefusal(index, str(name), "not a field of a change")
    key = given.get("fact_key")
    if not isinstance(key, str) or key not in limits:
        raise ChangeRefusal(index, "fact_key", f"one of {', '.join(sorted(limits))}")
    limit = limits[key]
    return FreeChange(
        fact_key=key,
        mode=_mode(index, given.get("mode"), limit),
        value=_value(index, key, given.get("value"), limit, current_month),
        first_month=_first_month(index, given.get("first_month"), current_month),
        months=_months(index, given.get("months")),
    )


def _covered(change: FreeChange, current_month: date) -> set[int]:
    """The change's months among the six, as offsets from the current month."""
    start = month_index(change.first_month) - month_index(current_month)
    end = SCENARIO_MONTHS if change.months is None else min(SCENARIO_MONTHS, start + change.months)
    return set(range(start, end))


def check_free_changes(
    given: Sequence[object], limits: Mapping[str, ChangeLimit], current_month: date
) -> tuple[FreeChange, ...]:
    """The changes as typed values, or a `ChangeRefusal` naming the first change and field
    refused. `given`: a list of objects with `fact_key`, `mode` (`set` or `add`, default `set`),
    `value` (money in euros as a whole number or a `Decimal` of whole cents, or as `Money`; a
    count; a code), `first_month` (a date or `YYYY-MM-01`) and `months` (none: to the end).
    `limits`: what a change may set, per fact key (`engines.scenarios.free_change_limits`);
    `current_month`: the first day of the baseline's current month. One to eight changes; of two
    changes of one fact key that cover a month in common, the later one is refused."""
    if isinstance(given, str) or not isinstance(given, Sequence):
        raise ChangeRefusal(None, "changes", "a list of changes")
    if not given:
        raise ChangeRefusal(None, "changes", "at least one change")
    if len(given) > MAX_FREE_CHANGES:
        raise ChangeRefusal(None, "changes", f"at most {MAX_FREE_CHANGES} changes")
    changes = tuple(
        _free_change(index, item, limits, current_month) for index, item in enumerate(given)
    )
    for later, change in enumerate(changes):
        covered = _covered(change, current_month)
        for earlier, other in enumerate(changes[:later]):
            if other.fact_key == change.fact_key and covered & _covered(other, current_month):
                raise ChangeRefusal(
                    later,
                    "first_month",
                    f"changes {change.fact_key} in a month changes[{earlier}] also changes it",
                )
    _check_situations_have_their_job(changes, current_month)
    return changes


# The engine applies a main situation change only in the months an earned-income change covers,
# when there is one (a job's situation lasts as long as the job; `engines.scenarios`).
_SITUATION_KEY = "situation.main"
_EARNED_KEY = "income.earned_monthly_gross"


def _check_situations_have_their_job(changes: tuple[FreeChange, ...], current_month: date) -> None:
    """With earned-income changes, the engine drops a situation change's months none of them
    covers without a word: a situation change must lie within them, or it is refused (on
    `first_month` when its first month is outside them, else on `months`)."""
    earned = [c for c in changes if c.fact_key == _EARNED_KEY]
    if not earned:
        return
    job_months = set().union(*(_covered(c, current_month) for c in earned))
    for index, change in enumerate(changes):
        if change.fact_key != _SITUATION_KEY:
            continue
        covered = _covered(change, current_month)
        if covered <= job_months:
            continue
        start = month_index(change.first_month) - month_index(current_month)
        raise ChangeRefusal(
            index,
            "first_month" if start not in job_months else "months",
            f"a situation change applies only in the months of the {_EARNED_KEY} changes, "
            "and its months go beyond them",
        )
