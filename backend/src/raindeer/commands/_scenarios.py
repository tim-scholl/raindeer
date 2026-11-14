"""What `save_scenario`, `confirm_life_event` and the preview share (ADR-0029, D21; task 6.11).

A scenario request names a type and its inputs as the What if form sends them: money as `Money`
(cents, like every amount of the API), a month as an ISO date (`YYYY-MM-01`), a choice or a
municipality as a code, a boolean, a whole number. `compute_scenario` reads them against the
type's catalog spec and runs the scenario engine over the case file and the reviewed parameters
for six months from the current month.

`write_life_event` turns a scenario's resolved changes into facts told by the user (ADR-0029;
owner, task 6.11 review):
- a periodic fact (income) once per month of the change, bounded by the month, superseding that
  month's confirmed fact; a document's proposed income stays for its review (a document
  supersedes a life event's income, not the reverse). A change with a restore month (a job of a
  set duration) also writes that month with the value the rules read for it before the change
  (the baseline's), so the job's pay isn't carried forward (D17); a restore month with its own
  confirmed fact keeps it, and with no value before nothing is written;
- any other fact as an onboarding answer: it supersedes the key's confirmed and proposed facts
  and holds from now on (ADR-0008: one confirmed fact per key). `confirm_life_event` therefore
  takes such a change only once its first month has started.
An `add` change adds to the value the rules read before the change (income carried forward,
D17), so the facts give what the scenario showed.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Annotated

from pydantic import Field, StrictBool, StrictInt, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._benefits import read_case_file
from raindeer.commands._facts import fact_ref, new_user_fact, supersede_open
from raindeer.commands._framework import CommandContext, CommandInput
from raindeer.db.repositories import FactRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.fact_keys import fact_key
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.refs import ResultRef
from raindeer.domain.scenarios import (
    ChangeMode,
    InputKind,
    ResolvedChange,
    ScenarioInputError,
    ScenarioSpec,
    add_months,
)
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import Code, FactValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules.case_inputs import CaseFile, income_month_of, valid_fact
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import ScenarioResult, baseline_from_case, run
from raindeer.intake.facts import month_bounds
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.crypto import FieldCipher

# A spec has a handful of inputs; the limit only bounds what a request can carry.
_MAX_INPUTS = 32
# The error type a refused input gets in a 422's detail.
INPUT_ERROR = "scenario_input"

type ScenarioInputValue = (
    Money | StrictBool | StrictInt | Annotated[str, StringConstraints(max_length=64)]
)


class ScenarioRequest(CommandInput):
    """A scenario as the What if form sends it; the spec decides what each input must be."""

    type: ScenarioType
    inputs: Annotated[dict[Code, ScenarioInputValue], Field(max_length=_MAX_INPUTS)]


class ScenarioRequestError(ValueError):
    """A request the spec refuses; `loc` and `type` as in a 422's detail (no input value)."""

    def __init__(self, loc: list[str], type: str) -> None:
        super().__init__(f"{'.'.join(loc)}: {type}")
        self.loc = loc
        self.type = type


def _spec(type: ScenarioType) -> ScenarioSpec:
    spec = scenario_specs().get(type)
    if spec is None:
        raise ScenarioRequestError(["type"], "no_spec")
    return spec


def _typed(spec: ScenarioSpec, name: str, value: ScenarioInputValue) -> object:
    """The value as `check_inputs` takes it: a month's ISO date as a date. Money must come as
    cents, because `check_inputs` would read a bare number as euros."""
    try:
        kind = spec.input(name).kind
    except KeyError:
        return value  # `check_inputs` names an unknown input
    if kind is InputKind.MONEY and not isinstance(value, Money):
        raise ScenarioInputError(name, "an amount in cents")
    if kind is InputKind.MONTH and isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ScenarioInputError(name, "a month as YYYY-MM-01") from None
    return value


def typed_inputs(spec: ScenarioSpec, given: Mapping[str, ScenarioInputValue]) -> dict[str, object]:
    return {name: _typed(spec, name, value) for name, value in given.items()}


async def compute_scenario(
    session: AsyncSession, cipher: FieldCipher, request: ScenarioRequest, today: date
) -> ScenarioResult:
    """Six months from today's month of the request's scenario over the user's case file.
    Raises ScenarioRequestError naming the input the spec refuses."""
    spec = _spec(request.type)
    try:
        inputs = typed_inputs(spec, request.inputs)
        case = await read_case_file(session, cipher)
        parameters = await CorpusRepository(session).reviewed_parameter_periods()
        baseline = baseline_from_case(case, today.replace(day=1), parameters, REFERENCE_TABLES)
        return run(spec, inputs, baseline, parameters, REFERENCE_TABLES)
    except ScenarioInputError as error:
        # `from None`: the message may quote the limits, never needed in the response.
        raise ScenarioRequestError(["inputs", error.input_name], INPUT_ERROR) from None


# --- Confirming: the changes as facts ------------------------------------------------------------


def _plus(base: FactValue | None, value: FactValue) -> FactValue:
    """`value` added to `base` (none: zero); a spec adds only amounts and counts."""
    if isinstance(value, MoneyValue):
        amount = base.value if isinstance(base, MoneyValue) else Money.zero()
        return MoneyValue(value=amount + value.value)
    if isinstance(value, IntegerValue):
        count = base.value if isinstance(base, IntegerValue) else 0
        return IntegerValue(value=count + value.value)
    raise ValueError(f"a {value.type} can't be added to")


def _base(case: CaseFile, key: str, month: date) -> FactValue | None:
    """The key's value the rules read for the month: a periodic (income) key's from the month
    with income, carried forward (D17), any other key's valid in the month."""
    if fact_key(key).periodic:
        carried = income_month_of(case, month)
        found = None if carried is None else valid_fact(case, key, carried)
    else:
        found = valid_fact(case, key, month)
    return None if found is None else found.value


def _value(case: CaseFile, change: ResolvedChange, month: date) -> FactValue:
    if change.mode is ChangeMode.ADD:
        return _plus(_base(case, change.fact_key, month), change.value)
    return change.value


async def _month_fact(
    ctx: CommandContext, key: str, month: date, value: FactValue
) -> list[ResultRef]:
    """A periodic fact for the month, superseding the month's confirmed one."""
    replaced, superseded = await supersede_open(ctx, key, month=month, proposals=False)
    first, last = month_bounds(month)
    fact = new_user_fact(
        ctx,
        key,
        value,
        FactStatus.CONFIRMED,
        valid_from=first,
        valid_to=last,
        supersedes_id=replaced,
    )
    await FactRepository(ctx.session, ctx.cipher).add(fact)
    return [*superseded, fact_ref(fact)]


async def _each_month(
    ctx: CommandContext, case: CaseFile, change: ResolvedChange
) -> list[ResultRef]:
    if change.months is None:
        raise ValueError(f"{change.fact_key}: a periodic change has its months")
    refs: list[ResultRef] = []
    for offset in range(change.months):
        month = add_months(change.first_month, offset)
        refs += await _month_fact(ctx, change.fact_key, month, _value(case, change, month))
    restore = change.restore_month
    # A month with its own confirmed income keeps it; else it gets what the rules read for it
    # before the change (the scenario's baseline there), if anything.
    if restore is not None and valid_fact(case, change.fact_key, restore) is None:
        before = _base(case, change.fact_key, restore)
        if before is not None:
            refs += await _month_fact(ctx, change.fact_key, restore, before)
    return refs


async def _as_answered(
    ctx: CommandContext, case: CaseFile, change: ResolvedChange
) -> list[ResultRef]:
    """As an onboarding answer (`answer_onboarding`): the key's open facts superseded."""
    value = _value(case, change, change.first_month)
    replaced, superseded = await supersede_open(ctx, change.fact_key, month=None, proposals=True)
    fact = new_user_fact(ctx, change.fact_key, value, FactStatus.CONFIRMED, supersedes_id=replaced)
    await FactRepository(ctx.session, ctx.cipher).add(fact)
    return [*superseded, fact_ref(fact)]


async def write_life_event(
    ctx: CommandContext, changes: Sequence[ResolvedChange]
) -> list[ResultRef]:
    """The changes as confirmed facts told by the user (module docstring)."""
    # Read once before writing: an `add` adds to the value before the life event.
    case = await read_case_file(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for change in changes:
        if fact_key(change.fact_key).periodic:
            refs += await _each_month(ctx, case, change)
        else:
            refs += await _as_answered(ctx, case, change)
    return refs
