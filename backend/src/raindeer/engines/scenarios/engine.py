"""Running a scenario over its baseline (ADR-0029, D21, D22; task 6.10).

`run` checks the inputs against the spec (and a municipality against the reference tables),
resolves the spec's changes, applies them to each baseline month's inputs and computes both
sides with the rules (`compute_month`): yleistuki, then housing allowance counting it, then
toimeentulotuki counting both and the housing allowance as computed, on either side, so like is
compared with like. Then per month and benefit the two amounts and their difference, the
applicant's gross wages and the totals before tax, the what-changes items that apply, and a trace
per benefit for the first month that changes.

How a change reaches the rules' inputs: earned income sets (or adds to) the applicant's wages;
the other members' income their other income (as `case_inputs` reads the fact); rent, utilities
(and with them water paid separately, D16), the municipality, adults and children their input,
each told by the user. `situation.main` has no input of the rules; it decides whether yleistuki
applies (ADR-0028: to a person receiving it, or unemployed or working part-time), so a job that
ends can bring yleistuki and a full-time job can take it away. When it applies, housing
allowance and toimeentulotuki count it. A scenario that also changes the earned income sets the
situation only in the months that change covers (a job's situation lasts as long as the job);
confirming still sets it from the start (ADR-0029). Full-time work while receiving yleistuki
keeps the earnings adjustment, with an assumption code in the yleistuki trace; a yleistuki that
doesn't apply has a trace with a reason code instead of the rules' steps.

What changes: an item conditioned on benefits holds when the household has one of them; a
`your_action` item only when a decision pays it in a month shown (the duties are the
recipient's), the other items also when either side computes an amount above zero.

Free-form changes (ADR-0033, task 11.2): `run_changes` takes changes given directly and computes
the same six months through the same core as `run` (`_core`), without a spec's what-changes
items; `free_change_limits` says what a free-form change may set.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Final

from raindeer.domain.corpus import ServedParameter
from raindeer.domain.fact_keys import ProvenanceKind, fact_key
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.scenarios import (
    ChangeLimit,
    ChangeMode,
    ChangeRefusal,
    Condition,
    FreeChange,
    InputKind,
    InputScalar,
    ResolvedChange,
    ScenarioInputError,
    ScenarioSpec,
    WhatChangesKind,
    check_inputs,
    month_index,
    resolve_changes,
    widest_range,
)
from raindeer.domain.values import (
    CodeValue,
    FactValue,
    FactValueType,
    IntegerValue,
    Money,
    MoneyValue,
)
from raindeer.engines.rules import RULES_VERSION, case_inputs
from raindeer.engines.rules.assess import BENEFITS, HOUSING_ALLOWANCE_TOLERANCE, SITUATION
from raindeer.engines.rules.inputs import (
    Assumption,
    Earner,
    IncomeComponent,
    IncomeKind,
    InputValue,
    MonthInputs,
)
from raindeer.engines.rules.month import compute_month
from raindeer.engines.rules.params import MissingParameterError, RuleParameters, RuleTables
from raindeer.engines.rules.trace import ReasonCode, Trace
from raindeer.engines.scenarios.baseline import Baseline, BaselineMonth
from raindeer.engines.scenarios.result import (
    BenefitMonth,
    BenefitTrace,
    ChangesResult,
    MonthResult,
    ScenarioResult,
    Side,
)

# ADR-0028: yleistuki applies to a person in these situations, or one receiving it.
_YLEISTUKI_SITUATIONS: Final = frozenset({"unemployed", "part_time_work"})
_FULL_TIME: Final = "full_time_work"
# The main situations the engine tells apart; a free-form change sets one of them (task 11.2).
_SITUATION_CODES: Final = _YLEISTUKI_SITUATIONS | {_FULL_TIME}
# The fact keys a change can set: the rules' inputs, and the main situation.
_APPLIED: Final = frozenset(
    {
        case_inputs.EARNED,
        case_inputs.OTHERS_INCOME,
        case_inputs.RENT,
        case_inputs.UTILITIES,
        case_inputs.MUNICIPALITY,
        case_inputs.ADULTS,
        case_inputs.CHILDREN,
        SITUATION,
    }
)
# What the user enters in the What if form is told by the user.
_TOLD: Final = ProvenanceKind.USER


@dataclass(frozen=True, slots=True)
class _Computed:
    """One side of one month: each benefit's amount and trace, and the gross wages (None when
    the month's facts are missing)."""

    sides: Mapping[BenefitCode, Side]
    traces: Mapping[BenefitCode, Trace]
    wages: Money | None
    wages_provenance: ProvenanceKind | None


# --- Inputs ----------------------------------------------------------------------------------


def _checked_inputs(
    spec: ScenarioSpec, given: Mapping[str, object], current_month: date, tables: RuleTables
) -> dict[str, InputScalar]:
    checked = check_inputs(spec, given, current_month)
    for item in spec.inputs:
        if item.kind is not InputKind.MUNICIPALITY or item.name not in checked:
            continue
        if checked[item.name] not in tables.municipalities:
            raise ScenarioInputError(item.name, "not a municipality of the reference tables")
    return checked


def _check_applied(spec: ScenarioSpec) -> None:
    for change in spec.changes:
        if change.fact_key not in _APPLIED:
            raise ValueError(f"the scenario engine doesn't apply {change.fact_key}")


def _check_changes(changes: tuple[ResolvedChange, ...], tables: RuleTables) -> None:
    """What the core needs of any change, given directly or resolved from a spec: a fact it
    applies, and a municipality of the reference tables."""
    for index, change in enumerate(changes):
        if change.fact_key not in _APPLIED:
            raise ChangeRefusal(
                index, "fact_key", f"the scenario engine doesn't apply {change.fact_key}"
            )
        if change.fact_key == case_inputs.MUNICIPALITY and (
            not isinstance(change.value, CodeValue)
            or change.value.value not in tables.municipalities
        ):
            raise ChangeRefusal(index, "value", "not a municipality of the reference tables")


def free_change_limits(specs: Iterable[ScenarioSpec], tables: RuleTables) -> dict[str, ChangeLimit]:
    """What a free-form change may set, per fact key the engine applies (ADR-0033, task 11.2):
    an amount or a count within the widest limits any of the catalog specs allows for the key,
    a municipality of the reference tables, or a main situation the engine tells apart. A key no
    spec changes gets no limit, so no free-form change sets it."""
    specs = tuple(specs)
    limits: dict[str, ChangeLimit] = {}
    for key in sorted(_APPLIED):
        if key == case_inputs.MUNICIPALITY:
            limits[key] = ChangeLimit(
                kind=InputKind.MUNICIPALITY, codes=tuple(sorted(tables.municipalities))
            )
        elif key == SITUATION:
            limits[key] = ChangeLimit(kind=InputKind.CHOICE, codes=tuple(sorted(_SITUATION_CODES)))
        elif (found := widest_range(key, specs)) is not None:
            money = fact_key(key).value_type is FactValueType.MONEY
            kind = InputKind.MONEY if money else InputKind.INTEGER
            limits[key] = ChangeLimit(kind=kind, minimum=found[0], maximum=found[1])
    return limits


# --- Applying the changes to a month ---------------------------------------------------------


def _covers(change: ResolvedChange, month: date) -> bool:
    if month < change.first_month:
        return False
    return (
        change.months is None
        or month_index(month) < month_index(change.first_month) + change.months
    )


def _money(value: FactValue) -> Money:
    if not isinstance(value, MoneyValue):
        raise TypeError("the change sets an amount")
    return value.value


def _integer(value: FactValue) -> int:
    if not isinstance(value, IntegerValue):
        raise TypeError("the change sets a count")
    return value.value


def _code(value: FactValue) -> str:
    if not isinstance(value, CodeValue):
        raise TypeError("the change sets a code")
    return value.value


def _told[T](value: T) -> InputValue[T]:
    return InputValue[T](value=value, provenance=_TOLD)


def _income(
    income: tuple[IncomeComponent, ...],
    kind: IncomeKind,
    earner: Earner,
    amount: Money,
    *,
    add: bool,
) -> tuple[IncomeComponent, ...]:
    """The income with `amount` of the kind and earner set (replacing theirs) or added."""
    told = IncomeComponent(kind=kind, earner=earner, amount=amount, provenance=_TOLD)
    if add:
        return (*income, told)
    kept = tuple(c for c in income if not (c.kind is kind and c.earner is earner))
    return (*kept, told)


def _amount(current: InputValue[Money], value: Money, *, add: bool) -> InputValue[Money]:
    return _told(current.value + value if add else value)


def _count(current: InputValue[int], value: int, *, add: bool) -> InputValue[int]:
    return _told(current.value + value if add else value)


def _apply(inputs: MonthInputs, change: ResolvedChange) -> MonthInputs:
    add = change.mode is ChangeMode.ADD
    match change.fact_key:
        case case_inputs.EARNED:
            amount = _money(change.value)
            income = _income(inputs.income, IncomeKind.WAGES, Earner.APPLICANT, amount, add=add)
            return inputs.evolve(income=income)
        case case_inputs.OTHERS_INCOME:
            amount = _money(change.value)
            income = _income(inputs.income, IncomeKind.OTHER, Earner.OTHER_MEMBERS, amount, add=add)
            return inputs.evolve(income=income)
        case case_inputs.RENT:
            return inputs.evolve(rent=_amount(inputs.rent, _money(change.value), add=add))
        case case_inputs.UTILITIES:
            utilities = _amount(inputs.utilities, _money(change.value), add=add)
            # D16: utilities on top of the rent are water; heating is in the rent.
            return inputs.evolve(
                utilities=utilities,
                water_paid_separately=_told(utilities.value > Money.zero()),
                heating_paid_separately=_told(False),
            )
        case case_inputs.MUNICIPALITY:
            return inputs.evolve(municipality=_told(_code(change.value)))
        case case_inputs.ADULTS:
            return inputs.evolve(adults=_count(inputs.adults, _integer(change.value), add=add))
        case case_inputs.CHILDREN:
            children = _count(inputs.children, _integer(change.value), add=add)
            # As `case_inputs` marks a household with children.
            assumptions = set(inputs.assumptions) - {Assumption.CHILD_BENEFIT_AS_RECORDED}
            if children.value > 0:
                assumptions.add(Assumption.CHILD_BENEFIT_AS_RECORDED)
            return inputs.evolve(children=children, assumptions=frozenset(assumptions))
    raise ValueError(f"the scenario engine doesn't apply {change.fact_key}")


def _situation_covers(
    change: ResolvedChange, changes: tuple[ResolvedChange, ...], month: date
) -> bool:
    """A situation change covers the month; with earned-income changes, only while one of them
    does (a one-month job is full-time work for that month, not the six shown)."""
    earned = [c for c in changes if c.fact_key == case_inputs.EARNED]
    if not _covers(change, month):
        return False
    return not earned or any(_covers(c, month) for c in earned)


def _scenario_month(
    month: BaselineMonth, inputs: MonthInputs, changes: tuple[ResolvedChange, ...]
) -> tuple[MonthInputs, str | None]:
    """The month's inputs and main situation with the changes that cover it applied."""
    situation = month.situation
    for change in changes:
        if change.fact_key == SITUATION:
            if _situation_covers(change, changes, month.month):
                situation = _code(change.value)
        elif _covers(change, month.month):
            inputs = _apply(inputs, change)
    return inputs, situation


# --- Computing a side ------------------------------------------------------------------------


def _refused_trace(code: BenefitCode, month: date, reason: ReasonCode, tables: RuleTables) -> Trace:
    return Trace(
        benefit=code,
        month=month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=(),
        reason=reason,
    )


def _refused(
    month: date, reason: ReasonCode, missing: tuple[str, ...], tables: RuleTables
) -> _Computed:
    side = Side(amount=None, provenance=None, reason=reason, missing=missing)
    return _Computed(
        sides={code: side for code in BENEFITS},
        traces={code: _refused_trace(code, month, reason, tables) for code in BENEFITS},
        wages=None,
        wages_provenance=None,
    )


def _compute(
    inputs: MonthInputs,
    receives: bool,
    situation: str | None,
    params: RuleParameters,
    tables: RuleTables,
) -> _Computed:
    """Raises MissingParameterError naming a missing parameter."""
    applies = receives or situation in _YLEISTUKI_SITUATIONS
    results = compute_month(inputs, params, tables, receives_yleistuki=applies)
    sides: dict[BenefitCode, Side] = {}
    traces: dict[BenefitCode, Trace] = {}
    for result in results.all:
        trace = result.trace
        if result.amount is None:
            side = Side(amount=None, provenance=None, reason=result.reason)
        elif result.benefit is BenefitCode.YLEISTUKI and not applies:
            side = Side(amount=Money.zero(), provenance=result.provenance, applies=False)
            trace = _refused_trace(
                result.benefit, inputs.month, ReasonCode.YLEISTUKI_NOT_APPLICABLE, tables
            )
        else:
            side = Side(amount=result.amount, provenance=result.provenance)
            if result.benefit is BenefitCode.YLEISTUKI and receives and situation == _FULL_TIME:
                assumptions = {*trace.assumptions, Assumption.FULL_TIME_WORK_ADJUSTED}
                trace = trace.evolve(assumptions=tuple(sorted(assumptions)))
        sides[result.benefit] = side
        traces[result.benefit] = trace
    wages = sum((c.amount for c in inputs.income if c.kind is IncomeKind.WAGES), Money.zero())
    return _Computed(
        sides=sides, traces=traces, wages=wages, wages_provenance=_wages_provenance(inputs)
    )


def _wages_provenance(inputs: MonthInputs) -> ProvenanceKind:
    """A wage from a fact carried forward from an earlier month is an estimate (D17); one the
    scenario sets has no source fact and is told by the user. Several sources: calculated."""
    carried = Assumption.INCOME_CARRIED_FORWARD in inputs.assumptions
    found = {
        ProvenanceKind.ESTIMATED if carried and c.sources else c.provenance
        for c in inputs.income
        if c.kind is IncomeKind.WAGES
    }
    if not found:
        return ProvenanceKind.ESTIMATED if carried else ProvenanceKind.CALCULATED
    if ProvenanceKind.ESTIMATED in found:
        return ProvenanceKind.ESTIMATED
    return found.pop() if len(found) == 1 else ProvenanceKind.CALCULATED


@dataclass(frozen=True, slots=True)
class _Month:
    month: BaselineMonth
    baseline: _Computed
    scenario: _Computed
    inputs_change: bool


def _month(
    month: BaselineMonth,
    changes: tuple[ResolvedChange, ...],
    served: tuple[ServedParameter, ...],
    tables: RuleTables,
) -> _Month:
    if month.inputs is None:
        refused = _refused(month.month, ReasonCode.MISSING_FACT, month.missing, tables)
        return _Month(month, refused, refused, inputs_change=False)
    inputs, situation = _scenario_month(month, month.inputs, changes)
    params = RuleParameters.for_month(month.month, served)
    try:
        baseline = _compute(month.inputs, month.receives_yleistuki, month.situation, params, tables)
        scenario = _compute(inputs, month.receives_yleistuki, situation, params, tables)
    except MissingParameterError as error:
        refused = _refused(month.month, ReasonCode.MISSING_PARAMETER, (error.name,), tables)
        baseline = scenario = refused
    changed = inputs != month.inputs or situation != month.situation
    return _Month(month, baseline, scenario, inputs_change=changed)


# --- The result ------------------------------------------------------------------------------


def _difference(scenario: Money | None, baseline: Money | None) -> Money | None:
    return None if scenario is None or baseline is None else scenario - baseline


def _total(computed: _Computed) -> Money | None:
    amounts = [side.amount for side in computed.sides.values()]
    if computed.wages is None or any(a is None for a in amounts):
        return None
    return sum((a for a in amounts if a is not None), computed.wages)


def _benefit_month(item: _Month, code: BenefitCode) -> BenefitMonth:
    baseline, scenario = item.baseline.sides[code], item.scenario.sides[code]
    paid = item.month.paid_amount(code)
    # Only housing allowance: a yleistuki decision states the full daily rate while the month's
    # payment is adjusted by the wages, and toimeentulotuki decisions aren't compared (ADR-0028).
    differs = (
        code is BenefitCode.HOUSING_ALLOWANCE
        and paid is not None
        and baseline.amount is not None
        and abs((paid.amount - baseline.amount).cents) > HOUSING_ALLOWANCE_TOLERANCE.cents
    )
    return BenefitMonth(
        benefit=code,
        baseline=baseline,
        scenario=scenario,
        difference=_difference(scenario.amount, baseline.amount),
        paid=paid,
        paid_differs=differs,
    )


def _month_result(item: _Month) -> MonthResult:
    baseline_total, scenario_total = _total(item.baseline), _total(item.scenario)
    return MonthResult(
        month=item.month.month,
        benefits=tuple(_benefit_month(item, code) for code in BENEFITS),
        baseline_wages=item.baseline.wages,
        scenario_wages=item.scenario.wages,
        baseline_wages_provenance=item.baseline.wages_provenance,
        scenario_wages_provenance=item.scenario.wages_provenance,
        baseline_total=baseline_total,
        scenario_total=scenario_total,
        total_difference=_difference(scenario_total, baseline_total),
    )


def _trace(code: BenefitCode, months: list[_Month]) -> BenefitTrace:
    """The first month the amount changes, else the first whose inputs change, else the
    current month."""
    changing = [m for m in months if m.baseline.sides[code].amount != m.scenario.sides[code].amount]
    chosen = (changing or [m for m in months if m.inputs_change] or months)[0]
    return BenefitTrace(
        benefit=code,
        month=chosen.month.month,
        amount_changes=bool(changing),
        baseline=chosen.baseline.traces[code],
        scenario=chosen.scenario.traces[code],
    )


def _has_benefit(code: BenefitCode, months: list[_Month], *, paid_only: bool) -> bool:
    """A decision pays it in a month shown, or (unless `paid_only`) either side has an amount
    above zero."""
    for item in months:
        if item.month.paid_amount(code) is not None:
            return True
        if paid_only:
            continue
        for computed in (item.baseline, item.scenario):
            side = computed.sides.get(code)
            if side is not None and side.amount is not None and side.amount > Money.zero():
                return True
    return False


def _holds(
    condition: Condition | None,
    kind: WhatChangesKind,
    inputs: Mapping[str, InputScalar],
    months: list[_Month],
) -> bool:
    if condition is None:
        return True
    paid_only = kind is WhatChangesKind.YOUR_ACTION
    if condition.benefits and not any(
        _has_benefit(b, months, paid_only=paid_only) for b in condition.benefits
    ):
        return False
    return condition.input is None or inputs.get(condition.input) == condition.equals


def _core(
    changes: tuple[ResolvedChange, ...],
    baseline: Baseline,
    parameters: Iterable[ServedParameter],
    tables: RuleTables,
) -> tuple[list[_Month], ChangesResult]:
    """The one computation behind `run` and `run_changes`: the months as computed (for the
    what-changes conditions) and the result."""
    _check_changes(changes, tables)
    served = tuple(parameters)
    months = [_month(month, changes, served, tables) for month in baseline.months]
    results = tuple(_month_result(item) for item in months)
    differences = [m.total_difference for m in results]
    total = (
        None
        if any(d is None for d in differences)
        else sum((d for d in differences if d is not None), Money.zero())
    )
    result = ChangesResult(
        rules_version=RULES_VERSION,
        current_month=baseline.current_month,
        changes=changes,
        months=results,
        total_difference=total,
        traces=tuple(_trace(code, months) for code in BENEFITS),
    )
    return months, result


def run_changes(
    changes: Iterable[ResolvedChange | FreeChange],
    baseline: Baseline,
    parameters: Iterable[ServedParameter],
    tables: RuleTables,
) -> ChangesResult:
    """The six months of the changes against the baseline, as `run` computes a spec's (ADR-0033,
    task 11.2). `changes`: free-form changes as `check_free_changes` accepts them, or a spec's
    resolved changes, applied in the order given; a main situation change covers a month only
    while an earned-income change does, if there is one. Raises ChangeRefusal naming the change
    (index and field) of a fact the engine doesn't apply or a municipality the tables don't have.
    The limits of a free-form change are `check_free_changes`'s, with `free_change_limits`."""
    resolved = tuple(c.resolved() if isinstance(c, FreeChange) else c for c in changes)
    _, result = _core(resolved, baseline, parameters, tables)
    return result


def run(
    spec: ScenarioSpec,
    inputs: Mapping[str, object],
    baseline: Baseline,
    parameters: Iterable[ServedParameter],
    tables: RuleTables,
) -> ScenarioResult:
    """The scenario's six months against the baseline. `inputs` as the form sends them;
    `parameters`: every reviewed parameter with all its periods (each month picks its own,
    D15). Raises ScenarioInputError naming an input that is unknown, missing or outside the
    spec's limits, and ValueError for a spec changing a fact the engine doesn't apply."""
    _check_applied(spec)
    checked = _checked_inputs(spec, inputs, baseline.current_month, tables)
    months, result = _core(resolve_changes(spec, checked), baseline, parameters, tables)
    return ScenarioResult(
        type=spec.type,
        spec_version=spec.version,
        rules_version=result.rules_version,
        current_month=result.current_month,
        changes=result.changes,
        months=result.months,
        total_difference=result.total_difference,
        what_changes=tuple(
            item.code for item in spec.what_changes if _holds(item.when, item.kind, checked, months)
        ),
        traces=result.traces,
    )
