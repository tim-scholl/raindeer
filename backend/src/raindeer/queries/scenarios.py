"""GET /v1/scenarios, GET /v1/scenarios/{id} and POST /v1/scenarios/preview (ADR-0029, task 6.11);
the free-form changes' result a What if answer holds, served the same way (ADR-0033, task 11.3).

A saved scenario keeps the result computed when it was saved (`computed_at`): a snapshot, not
recomputed when the case file or the parameters change (D21). The preview computes the same
result from the inputs without storing anything and without an event.

Every amount carries its provenance: a benefit's amount the rules' own (calculated, or an
estimate on an assumed parameter, D15), a decision's paid amount the decision's, the wages the
engine's (a fact's, the user's for the scenario's own, an estimate when carried forward, D17);
totals and differences are calculated, or estimates when an amount they add up is one. Totals are
before tax: the applicant's gross wages and the three benefits (D22). Corpus citations in the
traces resolve as in the Benefits view, each to the Finnish wording in force on the trace's
month (`queries.benefits`).
"""

from collections.abc import Mapping, Sequence
from datetime import date
from uuid import UUID

import structlog
from pydantic import AwareDatetime, TypeAdapter, ValidationError

from raindeer.commands._scenarios import ScenarioInputValue, ScenarioRequest, compute_scenario
from raindeer.db.repositories import ScenarioRepository
from raindeer.domain.corpus import SectionKey, StatuteId
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.models import Scenario
from raindeer.domain.refs import ObjectRef
from raindeer.domain.scenarios import ChangeMode, ResolvedChange
from raindeer.domain.statuses import ScenarioStatus
from raindeer.domain.values import Code, FactValue, Money
from raindeer.engines.rules.trace import ReasonCode
from raindeer.engines.scenarios import (
    BenefitMonth,
    BenefitTrace,
    ChangesResult,
    MonthResult,
    ScenarioResult,
    Side,
)
from raindeer.queries._view import Sourced, ViewContext, ViewModel, ViewNotFoundError
from raindeer.queries.benefits import CitationKey, TraceView, citation_keys, resolve_citations
from raindeer.queries.benefits import trace_view as benefit_trace_view
from raindeer.scenarios.catalog import scenario_specs

logger = structlog.get_logger(__name__)

_INPUTS: TypeAdapter[dict[str, ScenarioInputValue]] = TypeAdapter(dict[str, ScenarioInputValue])


class ScenarioSideView(ViewModel):
    """A benefit's amount on one side of one month, or the rules' reason for none (`missing`
    names the facts or the parameter lacking). `applies` false: yleistuki doesn't apply to the
    situation, so it is zero."""

    amount: Sourced[Money] | None
    reason: ReasonCode | None
    missing: list[str]
    applies: bool


class PaidAmountView(ViewModel):
    """What an active decision pays in the month."""

    amount: Sourced[Money]
    decision: ObjectRef


class ScenarioBenefitMonthView(ViewModel):
    benefit: BenefitCode
    baseline: ScenarioSideView
    scenario: ScenarioSideView
    # Scenario minus baseline; None unless both have an amount.
    difference: Sourced[Money] | None
    paid: PaidAmountView | None
    # Housing allowance only: the decision pays more than 1 EUR more or less than the baseline.
    paid_differs: bool


class ScenarioMonthView(ViewModel):
    month: date
    # In `BENEFITS` order: yleistuki, housing allowance, toimeentulotuki.
    benefits: list[ScenarioBenefitMonthView]
    # The applicant's gross wages; None when the month's facts are missing.
    baseline_wages: Sourced[Money] | None
    scenario_wages: Sourced[Money] | None
    # Wages and benefits before tax (D22); None when a side lacks an amount.
    baseline_total: Sourced[Money] | None
    scenario_total: Sourced[Money] | None
    total_difference: Sourced[Money] | None


class ScenarioChangeView(ViewModel):
    """A fact the scenario sets, as resolved from its inputs: what confirming it creates. Monthly
    income from `first_month` for `months` months; another fact (`months` None) replaces the
    current one, confirmable once `first_month` has started. `add` adds to the current value."""

    fact_key: str
    mode: ChangeMode
    value: FactValue
    first_month: date
    months: int | None
    # The month after a job of a set duration: confirming gives it back the value from before.
    restore_month: date | None


class ScenarioTraceView(ViewModel):
    """How a benefit was calculated on both sides in the first month its amount changes; when it
    doesn't (`amount_changes` false), the first month whose inputs change."""

    benefit: BenefitCode
    month: date
    amount_changes: bool
    baseline: TraceView
    scenario: TraceView


class WhatChangesSourceView(ViewModel):
    """The corpus section an applying what-changes item cites, with the Finnish wording in force
    in the result's current month; `section_version_id` None when the corpus holds none."""

    code: Code
    statute_id: StatuteId
    section_key: SectionKey
    section_version_id: UUID | None


class ScenarioResultView(ViewModel):
    type: ScenarioType
    spec_version: int
    rules_version: str
    # The first of the six months.
    current_month: date
    changes: list[ScenarioChangeView]
    months: list[ScenarioMonthView]
    # The six months' total difference; None when a month has none.
    total_difference: Sourced[Money] | None
    # Codes of the spec's what-changes items that apply, in the spec's order.
    what_changes: list[Code]
    # The sources of those items that cite one, in the same order.
    what_changes_sources: list[WhatChangesSourceView]
    traces: list[ScenarioTraceView]


class ChangesResultView(ViewModel):
    """Free-form changes' six months (ADR-0033): a scenario's result without a spec's type,
    version or what-changes items. A free-form change has no restore month."""

    rules_version: str
    current_month: date
    changes: list[ScenarioChangeView]
    months: list[ScenarioMonthView]
    total_difference: Sourced[Money] | None
    traces: list[ScenarioTraceView]


class ScenarioItem(ViewModel):
    id: UUID
    type: ScenarioType
    status: ScenarioStatus
    # As sent: money in cents, months as ISO dates.
    inputs: dict[str, ScenarioInputValue]
    # The headline: the six months' total difference; None when a month lacks one or the
    # stored result can't be read.
    total_difference: Sourced[Money] | None
    rules_version: str
    # When the result was computed: when the scenario was saved (a snapshot, D21).
    computed_at: AwareDatetime
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ScenariosView(ViewModel):
    scenarios: list[ScenarioItem]


class ScenarioDetail(ScenarioItem):
    # The stored result; None when it can't be read.
    result: ScenarioResultView | None


# --- Provenance ----------------------------------------------------------------------------------


def _derived(sides: Sequence[Side], wages: Sequence[ProvenanceKind] = ()) -> ProvenanceKind:
    """A sum or difference of amounts is an estimate when one of them is: a benefit's amount or
    the wages (carried forward, D17)."""
    if any(side.provenance is ProvenanceKind.ESTIMATED for side in sides):
        return ProvenanceKind.ESTIMATED
    if ProvenanceKind.ESTIMATED in wages:
        return ProvenanceKind.ESTIMATED
    return ProvenanceKind.CALCULATED


def _wages(month: MonthResult) -> tuple[ProvenanceKind, ProvenanceKind]:
    """The wages' provenance on each side; `calculated` for a result saved before the engine
    told it."""
    return (
        month.baseline_wages_provenance or ProvenanceKind.CALCULATED,
        month.scenario_wages_provenance or ProvenanceKind.CALCULATED,
    )


def _sourced(amount: Money | None, provenance: ProvenanceKind) -> Sourced[Money] | None:
    return None if amount is None else Sourced[Money](value=amount, provenance=provenance)


def _side(side: Side) -> ScenarioSideView:
    amount = None
    if side.amount is not None and side.provenance is not None:
        amount = Sourced[Money](value=side.amount, provenance=side.provenance)
    return ScenarioSideView(
        amount=amount, reason=side.reason, missing=list(side.missing), applies=side.applies
    )


def _benefit_month(item: BenefitMonth) -> ScenarioBenefitMonthView:
    paid = None
    if item.paid is not None:
        paid = PaidAmountView(
            amount=Sourced[Money](value=item.paid.amount, provenance=item.paid.provenance),
            decision=item.paid.decision,
        )
    return ScenarioBenefitMonthView(
        benefit=item.benefit,
        baseline=_side(item.baseline),
        scenario=_side(item.scenario),
        difference=_sourced(item.difference, _derived([item.baseline, item.scenario])),
        paid=paid,
        paid_differs=item.paid_differs,
    )


def _month(month: MonthResult) -> ScenarioMonthView:
    baseline_wages, scenario_wages = _wages(month)
    baseline = _derived([b.baseline for b in month.benefits], [baseline_wages])
    scenario = _derived([b.scenario for b in month.benefits], [scenario_wages])
    both = _derived(
        [s for b in month.benefits for s in (b.baseline, b.scenario)],
        [baseline_wages, scenario_wages],
    )
    return ScenarioMonthView(
        month=month.month,
        benefits=[_benefit_month(b) for b in month.benefits],
        baseline_wages=_sourced(month.baseline_wages, baseline_wages),
        scenario_wages=_sourced(month.scenario_wages, scenario_wages),
        baseline_total=_sourced(month.baseline_total, baseline),
        scenario_total=_sourced(month.scenario_total, scenario),
        total_difference=_sourced(month.total_difference, both),
    )


def _all_sides(result: ScenarioResult | ChangesResult) -> list[Side]:
    return [s for m in result.months for b in m.benefits for s in (b.baseline, b.scenario)]


def _headline(result: ScenarioResult | ChangesResult) -> Sourced[Money] | None:
    """The six months' total difference."""
    wages = [p for m in result.months for p in _wages(m)]
    return _sourced(result.total_difference, _derived(_all_sides(result), wages))


# --- The views -----------------------------------------------------------------------------------


def _what_changes_sources(result: ScenarioResult) -> list[tuple[Code, str, str]]:
    """(code, statute, section) of the applying what-changes items that cite a section, in the
    spec's order. A type without a spec, or a code the spec no longer has, gives none."""
    spec = scenario_specs().get(result.type)
    if spec is None:
        return []
    applying = set(result.what_changes)
    return [
        (item.code, item.source.statute, item.source.section)
        for item in spec.what_changes
        if item.code in applying and item.source is not None
    ]


def result_citations(result: ScenarioResult | ChangesResult) -> set[CitationKey]:
    """The traces' citations, each for its trace's month, and a scenario's what-changes sources,
    for the current month (a saved snapshot cites the wording of its month)."""
    keys = {
        key
        for item in result.traces
        for trace in (item.baseline, item.scenario)
        for key in citation_keys(trace)
    }
    if isinstance(result, ScenarioResult):
        keys.update(
            (statute, section, result.current_month)
            for _, statute, section in _what_changes_sources(result)
        )
    return keys


def _change_view(change: ResolvedChange) -> ScenarioChangeView:
    return ScenarioChangeView(
        fact_key=change.fact_key,
        mode=change.mode,
        value=change.value,
        first_month=change.first_month,
        months=change.months,
        restore_month=change.restore_month,
    )


def _trace_view(trace: BenefitTrace, resolved: Mapping[CitationKey, UUID]) -> ScenarioTraceView:
    return ScenarioTraceView(
        benefit=trace.benefit,
        month=trace.month,
        amount_changes=trace.amount_changes,
        baseline=benefit_trace_view(trace.baseline, resolved),
        scenario=benefit_trace_view(trace.scenario, resolved),
    )


def result_view(result: ScenarioResult, resolved: Mapping[CitationKey, UUID]) -> ScenarioResultView:
    """The engine's result as served; `resolved` maps `result_citations` to section versions."""
    return ScenarioResultView(
        type=result.type,
        spec_version=result.spec_version,
        rules_version=result.rules_version,
        current_month=result.current_month,
        changes=[_change_view(c) for c in result.changes],
        months=[_month(m) for m in result.months],
        total_difference=_headline(result),
        what_changes=list(result.what_changes),
        what_changes_sources=[
            WhatChangesSourceView(
                code=code,
                statute_id=statute,
                section_key=section,
                section_version_id=resolved.get((statute, section, result.current_month)),
            )
            for code, statute, section in _what_changes_sources(result)
        ],
        traces=[_trace_view(t, resolved) for t in result.traces],
    )


def changes_result_view(
    result: ChangesResult, resolved: Mapping[CitationKey, UUID]
) -> ChangesResultView:
    """The engine's result for free-form changes, as `result_view` serves a scenario's."""
    return ChangesResultView(
        rules_version=result.rules_version,
        current_month=result.current_month,
        changes=[_change_view(c) for c in result.changes],
        months=[_month(m) for m in result.months],
        total_difference=_headline(result),
        traces=[_trace_view(t, resolved) for t in result.traces],
    )


def stored_result(scenario: Scenario) -> ScenarioResult | None:
    if scenario.results is None:
        return None
    try:
        return ScenarioResult.model_validate(scenario.results)
    except ValidationError:
        # A result of an older shape. The error quotes the values, so only the id is logged.
        logger.warning("scenario_result_unreadable", scenario_id=str(scenario.id))
        return None


def _inputs(scenario: Scenario) -> dict[str, ScenarioInputValue]:
    try:
        return _INPUTS.validate_python(scenario.inputs)
    except ValidationError:
        logger.warning("scenario_inputs_unreadable", scenario_id=str(scenario.id))
        return {}


def scenario_item(scenario: Scenario, result: ScenarioResult | None) -> ScenarioItem:
    headline = None
    if result is not None:
        headline = _headline(result)
    return ScenarioItem(
        id=scenario.id,
        type=scenario.type,
        status=scenario.status,
        inputs=_inputs(scenario),
        total_difference=headline,
        rules_version=scenario.rules_version,
        computed_at=scenario.created_at,
        created_at=scenario.created_at,
        updated_at=scenario.updated_at,
    )


async def load_scenarios(ctx: ViewContext) -> ScenariosView:
    """Newest first."""
    scenarios = await ctx.repo(ScenarioRepository).list()
    return ScenariosView(
        scenarios=[scenario_item(s, stored_result(s)) for s in reversed(scenarios)]
    )


async def load_scenario(ctx: ViewContext, scenario_id: UUID) -> ScenarioDetail:
    scenario = await ctx.repo(ScenarioRepository).get(scenario_id)
    if scenario is None:
        raise ViewNotFoundError(f"no scenario {scenario_id}")
    result = stored_result(scenario)
    view = None
    if result is not None:
        view = result_view(result, await resolve_citations(ctx, result_citations(result)))
    return ScenarioDetail(**dict(scenario_item(scenario, result)), result=view)


async def preview_scenario(ctx: ViewContext, request: ScenarioRequest) -> ScenarioResultView:
    """The scenario computed now, stored nowhere. Raises ScenarioRequestError naming a refused
    input."""
    result = await compute_scenario(ctx.session, ctx.cipher, request, ctx.today)
    return result_view(result, await resolve_citations(ctx, result_citations(result)))
