"""Scenario type specs from `docs/catalog/scenarios` (ADR-0029, task 6.9).

A spec is the reviewable side of a What if type: the questions the form asks, the facts the
answers change, what the user should know or do, the facts a confirmed scenario creates and
golden cases. The format is in `docs/catalog/README.md`; the models and the checks of a
scenario's inputs are `raindeer.domain.scenarios`.

`load_scenario_specs` refuses a spec whose fact keys aren't registered, whose sources aren't in
the corpus registry, whose inputs break the kinds' limits, whose `on_confirm` doesn't match its
`changes` or whose golden cases don't resolve as stated. Whether each cited section exists and
contains its quote needs the database, so `raindeer.scenarios.citations` checks that apart (on
the fixtures in the tests): the API starts before the corpus is ingested.
"""

from collections.abc import Iterable
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Final

import yaml
from pydantic import ValidationError

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.fact_keys import FACT_KEYS, FactValueError, fact_key, validate_fact_value
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.scenarios import (
    SCENARIO_MONTHS,
    Change,
    ChangeMode,
    Condition,
    InputKind,
    ScenarioInputError,
    ScenarioSpec,
    Source,
    ValueSpec,
    check_inputs,
    resolve_changes,
    scalar_fact_value,
)
from raindeer.domain.values import FactValueType

# Read from the repository checkout, like the other catalog specs.
SCENARIO_SPECS_DIR: Final = Path(__file__).resolve().parents[4] / "docs" / "catalog" / "scenarios"

# The fact type an input of each kind feeds. A choice feeds a code.
_FEEDS = MappingProxyType(
    {
        InputKind.MONEY: FactValueType.MONEY,
        InputKind.INTEGER: FactValueType.INTEGER,
        InputKind.BOOLEAN: FactValueType.BOOLEAN,
        InputKind.MUNICIPALITY: FactValueType.CODE,
        InputKind.CHOICE: FactValueType.CODE,
    }
)


class ScenarioSpecError(ValueError):
    """A scenario spec can't be read or breaks the format."""


def _repeated(values: Iterable[object]) -> list[str]:
    seen: set[object] = set()
    repeated: set[str] = set()
    for value in values:
        if value in seen:
            repeated.add(str(value))
        seen.add(value)
    return sorted(repeated)


def _input_problems(spec: ScenarioSpec) -> list[str]:
    problems: list[str] = []
    if _repeated(i.name for i in spec.inputs):
        problems.append(f"input names repeat: {_repeated(i.name for i in spec.inputs)}")
    for item in spec.inputs:
        if item.default_from is None:
            continue
        label = f"input {item.name}: default_from {item.default_from}"
        if item.default_from not in FACT_KEYS:
            problems.append(f"{label} isn't a registered fact key")
            continue
        key = fact_key(item.default_from)
        if item.kind is InputKind.MONTH or _FEEDS[item.kind] is not key.value_type:
            problems.append(
                f"{label} has type {key.value_type}, which a {item.kind} input can't fill"
            )
        elif item.kind is InputKind.CHOICE and (
            key.codes is None or not key.codes <= set(item.codes or ())
        ):
            problems.append(f"{label} has codes the choice doesn't offer")
        elif item.kind is InputKind.MUNICIPALITY and key.codes is not None:
            problems.append(f"{label} isn't a municipality number")
    return problems


def _condition_problems(spec: ScenarioSpec, label: str, condition: Condition | None) -> list[str]:
    if condition is None or condition.input is None:
        return []
    names = {i.name: i for i in spec.inputs}
    item = names.get(condition.input)
    if item is None:
        return [f"{label}: condition on unknown input {condition.input}"]
    if item.kind is InputKind.BOOLEAN and isinstance(condition.equals, bool):
        return []
    if item.kind is InputKind.CHOICE and condition.equals in (item.codes or ()):
        return []
    return [f"{label}: {condition.equals!r} isn't a value of {item.kind} input {item.name}"]


def _mapped_problems(
    spec: ScenarioSpec, label: str, value: ValueSpec, *, numbers: bool
) -> list[str]:
    """A map takes a choice's codes to codes, or (for `numbers`) to whole numbers."""
    item = next((i for i in spec.inputs if i.name == value.input), None)
    if item is None or item.kind is not InputKind.CHOICE or value.map is None:
        return [f"{label}: map goes with a choice input"]
    problems: list[str] = []
    if set(value.map) != set(item.codes or ()):
        problems.append(f"{label}: map must cover exactly the codes of {item.name}")
    for target in value.map.values():
        if numbers and not (isinstance(target, int) and 1 <= target <= SCENARIO_MONTHS):
            problems.append(f"{label}: months run from 1 to {SCENARIO_MONTHS}")
        if not numbers and not isinstance(target, str):
            problems.append(f"{label}: map targets are codes")
    return problems


def _value_problems(spec: ScenarioSpec, label: str, key: str, value: ValueSpec) -> list[str]:
    fact = fact_key(key)
    if value.constant is not None:
        constant = value.constant
        fits = {
            FactValueType.MONEY: isinstance(constant, int) and not isinstance(constant, bool),
            FactValueType.INTEGER: isinstance(constant, int) and not isinstance(constant, bool),
            FactValueType.BOOLEAN: isinstance(constant, bool),
            FactValueType.CODE: isinstance(constant, str),
        }.get(fact.value_type, False)
        if not fits:
            return [f"{label}: the constant doesn't fit a {fact.value_type} fact"]
        if isinstance(constant, str) and fact.codes is not None and constant not in fact.codes:
            return [f"{label}: {constant!r} isn't a code of {key}"]
        return []
    item = next((i for i in spec.inputs if i.name == value.input), None)
    if item is None:
        return [f"{label}: unknown input {value.input}"]
    if value.map is not None:
        problems = _mapped_problems(spec, label, value, numbers=False)
        if fact.value_type is not FactValueType.CODE:
            problems.append(f"{label}: a mapped input sets a code fact")
        elif fact.codes is not None and not set(map(str, value.map.values())) <= fact.codes:
            problems.append(f"{label}: the map has codes {key} doesn't allow")
        return problems
    if item.kind is InputKind.MONTH or _FEEDS[item.kind] is not fact.value_type:
        return [f"{label}: a {item.kind} input can't set a {fact.value_type} fact"]
    if (
        item.kind is InputKind.CHOICE
        and fact.codes is not None
        and not set(item.codes or ()) <= fact.codes
    ):
        return [f"{label}: the choice offers codes {key} doesn't allow"]
    return []


def _months_problems(spec: ScenarioSpec, label: str, months: ValueSpec) -> list[str]:
    if months.constant is not None:
        counted = months.constant
        ok = isinstance(counted, int) and not isinstance(counted, bool)
        if not ok or not 1 <= int(counted) <= SCENARIO_MONTHS:
            return [f"{label}: months run from 1 to {SCENARIO_MONTHS}"]
        return []
    if months.map is not None:
        return _mapped_problems(spec, label, months, numbers=True)
    item = next((i for i in spec.inputs if i.name == months.input), None)
    if item is None:
        return [f"{label}: unknown input {months.input}"]
    if (
        item.kind is not InputKind.INTEGER
        or item.minimum is None
        or item.maximum is None
        or not 1 <= item.minimum <= item.maximum <= SCENARIO_MONTHS
    ):
        return [f"{label}: months come from an integer input within 1 to {SCENARIO_MONTHS}"]
    return []


def _restore_problems(spec: ScenarioSpec, label: str, change: Change) -> list[str]:
    """Only a periodic change ends and gives back the earlier value; `unless` names an input."""
    restore = change.restore_after
    if restore is None:
        return []
    problems: list[str] = []
    if change.months is None:
        problems.append(f"{label}: restore_after goes with a periodic change")
    unless = restore.unless
    if unless is not None and (unless.benefits or unless.input is None):
        problems.append(f"{label}: restore_after's unless names an input, not benefits")
    return problems + _condition_problems(spec, f"{label} restore_after", unless)


def _change_problems(spec: ScenarioSpec) -> list[str]:
    problems: list[str] = []
    for index, change in enumerate(spec.changes):
        label = f"change {index + 1} ({change.fact_key})"
        if change.fact_key not in FACT_KEYS:
            problems.append(f"{label}: not a registered fact key")
            continue
        fact = fact_key(change.fact_key)
        if fact.periodic != (change.months is not None):
            problems.append(f"{label}: months go with periodic facts, and only with them")
        if change.mode is ChangeMode.ADD and fact.value_type not in {
            FactValueType.MONEY,
            FactValueType.INTEGER,
        }:
            problems.append(f"{label}: only an amount or a count can be added")
        problems += _value_problems(spec, label, change.fact_key, change.value)
        if change.months is not None:
            problems += _months_problems(spec, label, change.months)
        month = next((i for i in spec.inputs if i.name == change.from_month.input), None)
        if month is None or month.kind is not InputKind.MONTH:
            problems.append(f"{label}: from_month names a month input")
        if change.when is not None and change.when.benefits:
            problems.append(f"{label}: a change can't depend on the benefits, only on inputs")
        problems += _condition_problems(spec, label, change.when)
        problems += _restore_problems(spec, label, change)
    repeated = _repeated(c.fact_key for c in spec.changes)
    for key in repeated:
        if any(c.when is None for c in spec.changes if c.fact_key == key):
            problems.append(f"{key}: set more than once, so each change needs a condition")
    return problems


def _used_inputs(spec: ScenarioSpec) -> set[str]:
    used: set[str] = set()
    for change in spec.changes:
        used.add(change.from_month.input)
        for value in (change.value, change.months):
            if value is not None and value.input is not None:
                used.add(value.input)
        unless = None if change.restore_after is None else change.restore_after.unless
        for condition in (change.when, unless):
            if condition is not None and condition.input is not None:
                used.add(condition.input)
    for item in spec.what_changes:
        if item.when is not None and item.when.input is not None:
            used.add(item.when.input)
    return used


def _source_problems(label: str, source: Source | None) -> list[str]:
    if source is not None and source.statute not in STATUTES:
        return [f"{label}: {source.statute} isn't in the corpus"]
    return []


def _item_problems(spec: ScenarioSpec) -> list[str]:
    problems: list[str] = []
    if _repeated(i.code for i in spec.what_changes):
        problems.append(
            f"what_changes codes repeat: {_repeated(i.code for i in spec.what_changes)}"
        )
    for item in spec.what_changes:
        label = f"what_changes {item.code}"
        problems += _source_problems(label, item.source)
        problems += _condition_problems(spec, label, item.when)
    return problems


def _confirm_problems(spec: ScenarioSpec) -> list[str]:
    problems: list[str] = []
    facts = spec.on_confirm.facts
    if _repeated(facts):
        problems.append(f"on_confirm facts repeat: {_repeated(facts)}")
    changed = {c.fact_key for c in spec.changes}
    if set(facts) != changed:
        problems.append(
            f"on_confirm facts {sorted(set(facts))} don't match the changed facts {sorted(changed)}"
        )
    for obligation in spec.on_confirm.obligations:
        problems += _source_problems(f"obligation {obligation.code}", obligation.source)
    return problems


def _golden_problems(spec: ScenarioSpec) -> list[str]:
    problems: list[str] = []
    if _repeated(c.name for c in spec.golden_cases):
        problems.append("golden case names repeat")
    for case in spec.golden_cases:
        label = f"golden case {case.name}"
        if case.current_month.day != 1:
            problems.append(f"{label}: current_month is the first of a month")
            continue
        try:
            inputs = check_inputs(spec, case.inputs, case.current_month)
            got = resolve_changes(spec, inputs)
            want = [
                (
                    e.fact_key,
                    e.mode,
                    e.first_month,
                    e.months,
                    e.restore_month,
                    scalar_fact_value(e.fact_key, e.value),
                )
                for e in case.changes
            ]
            for e, value in zip(case.changes, [w[5] for w in want], strict=True):
                validate_fact_value(e.fact_key, value)
        except (ScenarioInputError, FactValueError, KeyError, ValueError) as error:
            problems.append(f"{label}: {error}")
            continue
        resolved = [
            (c.fact_key, c.mode, c.first_month, c.months, c.restore_month, c.value) for c in got
        ]
        if resolved != want:
            problems.append(f"{label}: resolving the inputs doesn't give the stated changes")
    return problems


def spec_problems(spec: ScenarioSpec) -> list[str]:
    """Every way the spec breaks the format; empty for a spec the loader accepts."""
    problems = _input_problems(spec) + _change_problems(spec) + _item_problems(spec)
    problems += _confirm_problems(spec)
    unused = sorted({i.name for i in spec.inputs} - _used_inputs(spec))
    if unused:
        problems.append(f"inputs that change nothing: {unused}")
    # Golden cases run the resolution, which assumes the rest holds.
    return problems or _golden_problems(spec)


def _read_spec(path: Path) -> ScenarioSpec:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return ScenarioSpec.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise ScenarioSpecError(f"{path.name}: {error}") from error


def load_scenario_specs(directory: Path | None = None) -> dict[ScenarioType, ScenarioSpec]:
    """Read and check every spec in the directory, one file per scenario type. Raises
    ScenarioSpecError on any problem."""
    directory = directory or SCENARIO_SPECS_DIR
    known = {f"{t}.yaml": t for t in ScenarioType}
    specs: dict[ScenarioType, ScenarioSpec] = {}
    for path in sorted(directory.glob("*.yaml")):
        scenario_type = known.get(path.name)
        if scenario_type is None:
            raise ScenarioSpecError(f"{path.name}: not a scenario type")
        spec = _read_spec(path)
        if spec.type is not scenario_type:
            raise ScenarioSpecError(f"{path.name}: declares type {spec.type}")
        problems = spec_problems(spec)
        if problems:
            raise ScenarioSpecError(f"{path.name}: " + "; ".join(problems))
        specs[scenario_type] = spec
    return specs


@cache
def scenario_specs() -> MappingProxyType[ScenarioType, ScenarioSpec]:
    """The checked specs from `docs/catalog/scenarios`, read once per process."""
    return MappingProxyType(load_scenario_specs())
