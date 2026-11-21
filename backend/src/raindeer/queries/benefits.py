"""GET /v1/benefits: every benefit the rules engine has assessed, grouped by status.

A benefit read from its stored assessment carries the provenance the rules gave it (ADR-0028): the
amount of a paid benefit is its decision's (`document`, or `user` once corrected), yleistuki's
daily amount x 21,5 is `calculated`, an estimate is `estimated`; the period of a paid benefit is
the decision's. A row without a readable assessment keeps the older labels: `calculated`, or
`estimated` for a benefit the user may be eligible for (task 1.9 rule, owner review in STATUS.md).

Each benefit carries the trace of its calculation (ADR-0028, task 6.8), read from the encrypted
`benefits.trace`, and, when its latest decision was compared, that decision's reproduction. The
list is the whole view: one row per benefit code at most, so there is no per-benefit route.
Corpus citations are ids that `GET /v1/corpus/section-versions/{id}` resolves: a parameter's
source already names its section version; a step's statute rule is resolved here to the Finnish
wording in force on the trace's month (None if the corpus holds none).
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import structlog
from pydantic import AwareDatetime, Field, ValidationError

from raindeer.corpus.finlex import page_url_of
from raindeer.db.repositories import BenefitRepository, DecisionRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    ParameterSourceKind,
    ParameterUnit,
    SectionVersion,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.models import Benefit, Decision
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import BenefitStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.engines.rules.assess import Reproduction, StoredAssessment
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES, RuleParameter
from raindeer.engines.rules.trace import (
    ReasonCode,
    RuleCitation,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
    TraceValue,
)
from raindeer.queries._items import DecisionSummary, decision_provenance, decision_summary
from raindeer.queries._view import Sourced, ViewContext, ViewModel

logger = structlog.get_logger(__name__)

# Status groups in the order the Benefits view shows them.
_STATUS_ORDER = {status: index for index, status in enumerate(BenefitStatus)}
_CODE_ORDER = {code: index for index, code in enumerate(BenefitCode)}

_HOUSING_NORM = "toimeentulotuki.housing_norm"

# A statute section to resolve: its statute, its key and the month to resolve it for.
CitationKey = tuple[str, str, date]


class BenefitSummary(ViewModel):
    id: UUID
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Sourced[Money] | None


class TraceFigure(Sourced[TraceValue]):
    """A value in a trace (money, count, flag, date, code or rate) with its provenance."""


class TraceCorpusSource(ViewModel):
    """A parameter written in a corpus section version."""

    kind: Literal[ParameterSourceKind.CORPUS]
    section_version_id: UUID


class TraceExternalSource(ViewModel):
    """A source outside the corpus: a decree, an act, Kela's page. The snapshot path is the
    repository's and isn't served."""

    kind: Literal[ParameterSourceKind.EXTERNAL]
    title: str
    # `url` is the stored source; `page_url` the statute's page on finlex.fi when `url` is
    # Finlex's open data API, which a browser shows as XML (task 9.6).
    url: str
    page_url: str | None
    # The date the source states, and the day it was read.
    published: date
    read_on: date


class TraceStatute(ViewModel):
    """A statute section a step applies. `section_version_id` is the Finnish wording in force on
    the trace's month; None if the corpus holds none."""

    kind: Literal[ParameterSourceKind.CORPUS]
    statute_id: str
    section_key: str
    subsection: int | None
    section_version_id: UUID | None


class TraceParameterView(ViewModel):
    name: str
    value: Decimal
    unit: ParameterUnit
    valid_from: date
    valid_to: date | None
    source: Annotated[TraceCorpusSource | TraceExternalSource, Field(discriminator="kind")]
    # The month is after the period: the last known value is used and the step is an estimate.
    assumed_unchanged: bool


class TraceInputView(ViewModel):
    name: str
    value: TraceFigure
    # The facts and decisions the value comes from; empty for an earlier step's result.
    sources: list[ObjectRef]


class TraceStepView(ViewModel):
    # An i18n key such as `housing_allowance.accepted_costs`.
    code: str
    inputs: list[TraceInputView]
    parameters: list[TraceParameterView]
    rules: list[Annotated[TraceStatute | TraceExternalSource, Field(discriminator="kind")]]
    result: TraceFigure


class TraceView(ViewModel):
    month: date
    rules_version: str
    tables_version: str
    # Empty when the rules refused to compute (`reason`).
    steps: list[TraceStepView]
    # i18n keys of the documented assumptions that applied.
    assumptions: list[Assumption]
    reason: ReasonCode | None


class ReproductionView(ViewModel):
    """A decision recomputed for the first month of its period on its own basis (D13).
    `per_day`: a yleistuki decision states a daily amount, so both amounts are daily."""

    decision: ObjectRef
    month: date
    per_day: bool
    decision_amount: Sourced[Money]
    # None when a fact or parameter the month needs is missing (`missing`) or the rules refuse.
    calculated_amount: Sourced[Money] | None
    differs: bool
    missing: list[str]
    trace: TraceView


class BenefitCard(ViewModel):
    """A benefit without its calculation: what the agents' `list_benefits` tool shows (no tool
    output changes with task 6.8, D18; a trace is long and not for the model yet)."""

    id: UUID
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Sourced[Money] | None
    period: Sourced[DatePeriod] | None
    # Facts and decisions the rules engine used.
    basis: list[ObjectRef]
    rules_version: str
    # The newest active decision about this benefit, if the file holds one.
    latest_decision: DecisionSummary | None
    updated_at: AwareDatetime


class BenefitCards(ViewModel):
    benefits: list[BenefitCard]


class BenefitItem(BenefitCard):
    # The rules' calculation for the month; None for a row without a readable one.
    trace: TraceView | None
    # What the month lacked: fact keys and parameter names.
    missing: list[str]
    # Only when the latest decision was compared (housing allowance and yleistuki).
    reproduction: ReproductionView | None


class BenefitsView(ViewModel):
    benefits: list[BenefitItem]


def _provenance(benefit: Benefit) -> ProvenanceKind:
    if benefit.status is BenefitStatus.MAYBE_ELIGIBLE:
        return ProvenanceKind.ESTIMATED
    return ProvenanceKind.CALCULATED


def amount_monthly(
    benefit: Benefit, stored: StoredAssessment | None = None
) -> Sourced[Money] | None:
    if benefit.amount_monthly is None:
        return None
    provenance = None if stored is None else stored.assessment.provenance
    return Sourced[Money](
        value=benefit.amount_monthly, provenance=provenance or _provenance(benefit)
    )


def _period_provenance(
    benefit: Benefit, decision: Decision | None, stored: StoredAssessment | None
) -> ProvenanceKind:
    """A paid or ended benefit's period is the covering decision's, which is the first object of
    the assessment's basis; an estimate's month is an estimate."""
    if stored is None or benefit.status is BenefitStatus.MAYBE_ELIGIBLE:
        return _provenance(benefit)
    basis = stored.assessment.basis
    if decision is not None and basis and basis[0].id == decision.id:
        return decision_provenance(decision, DecisionField.PERIOD)
    return ProvenanceKind.DOCUMENT


async def sorted_benefits(ctx: ViewContext) -> list[Benefit]:
    benefits = await ctx.repo(BenefitRepository).list()
    return sorted(
        benefits, key=lambda b: (_STATUS_ORDER[b.status], _CODE_ORDER[b.benefit_code], b.id)
    )


def latest_decisions(decisions: list[Decision]) -> dict[BenefitCode, Decision]:
    latest: dict[BenefitCode, Decision] = {}
    active = [d for d in decisions if d.status is DecisionStatus.ACTIVE]
    # Rows of one letter share its date: the later period is the latest, then the id.
    for decision in sorted(
        active,
        key=lambda d: (
            d.decision_date or date.min,
            date.min if d.period is None else d.period.start,
            d.id,
        ),
    ):
        # An active decision always has its benefit and date (domain/models.py).
        if decision.benefit is not None:
            latest[decision.benefit] = decision
    return latest


# --- The trace as served -------------------------------------------------------------------


def step_provenances(trace: Trace) -> list[ProvenanceKind]:
    """Whether each step's result is calculated or an estimate (D15). A step is an estimate when
    it reads a parameter carried past its period, when an earlier step is (it works on that
    result), when it is toimeentulotuki's housing norm in a year without a table (carried
    forward, no parameter), or when it is the last step of a trace that lists
    `parameters_assumed_unchanged`."""
    assumed_trace = Assumption.PARAMETERS_ASSUMED_UNCHANGED in trace.assumptions
    norm_carried = trace.month.year not in REFERENCE_TABLES.housing_norms
    shown: list[ProvenanceKind] = []
    estimate = False
    for index, step in enumerate(trace.steps):
        estimate = (
            estimate
            or any(p.assumed_unchanged for p in step.parameters)
            or (step.code == _HOUSING_NORM and norm_carried and assumed_trace)
            or (assumed_trace and index == len(trace.steps) - 1)
        )
        shown.append(ProvenanceKind.ESTIMATED if estimate else ProvenanceKind.CALCULATED)
    return shown


def citation_keys(trace: Trace) -> set[CitationKey]:
    """The statute sections the trace's steps apply, each with the month to resolve it for."""
    return {
        (rule.statute_id, rule.section_key, trace.month)
        for step in trace.steps
        for rule in step.rules
        if isinstance(rule, StatuteCitation)
    }


def _external(source: ExternalParameterSource) -> TraceExternalSource:
    return TraceExternalSource(
        kind=source.kind,
        title=source.title,
        url=source.url,
        page_url=page_url_of(source.url),
        published=source.published,
        read_on=source.read_on,
    )


def _parameter_view(parameter: RuleParameter) -> TraceParameterView:
    source = parameter.source
    shown: TraceCorpusSource | TraceExternalSource
    if isinstance(source, CorpusParameterSource):
        shown = TraceCorpusSource(kind=source.kind, section_version_id=source.section_version_id)
    else:
        shown = _external(source)
    return TraceParameterView(
        name=parameter.name,
        value=parameter.value,
        unit=parameter.unit,
        valid_from=parameter.valid_from,
        valid_to=parameter.valid_to,
        source=shown,
        assumed_unchanged=parameter.assumed_unchanged,
    )


def _rule_view(
    rule: RuleCitation, month: date, resolved: Mapping[CitationKey, UUID]
) -> TraceStatute | TraceExternalSource:
    if isinstance(rule, StatuteCitation):
        return TraceStatute(
            kind=rule.kind,
            statute_id=rule.statute_id,
            section_key=rule.section_key,
            subsection=rule.subsection,
            section_version_id=resolved.get((rule.statute_id, rule.section_key, month)),
        )
    return _external(rule)


def _input_view(item: TraceInput) -> TraceInputView:
    return TraceInputView(
        name=item.name,
        value=TraceFigure(value=item.value, provenance=item.provenance),
        sources=list(item.sources),
    )


def _step_view(
    step: TraceStep, month: date, provenance: ProvenanceKind, resolved: Mapping[CitationKey, UUID]
) -> TraceStepView:
    return TraceStepView(
        code=step.code,
        inputs=[_input_view(item) for item in step.inputs],
        parameters=[_parameter_view(p) for p in step.parameters],
        rules=[_rule_view(rule, month, resolved) for rule in step.rules],
        result=TraceFigure(value=step.result, provenance=provenance),
    )


def trace_view(trace: Trace, resolved: Mapping[CitationKey, UUID]) -> TraceView:
    """The engine's trace as served; `resolved` maps `citation_keys` to section version ids."""
    provenances = step_provenances(trace)
    return TraceView(
        month=trace.month,
        rules_version=trace.rules_version,
        tables_version=trace.tables_version,
        steps=[
            _step_view(step, trace.month, provenance, resolved)
            for step, provenance in zip(trace.steps, provenances, strict=True)
        ],
        assumptions=list(trace.assumptions),
        reason=trace.reason,
    )


def reproduction_view(
    reproduction: Reproduction, decision: Decision, resolved: Mapping[CitationKey, UUID]
) -> ReproductionView | None:
    """The stored reproduction of `decision`, or None when the decision's amount is no longer the
    one it was computed from (corrected since): its provenance would belong to another value,
    and the recomputation job replaces the reproduction."""
    if decision.amount != reproduction.decision_amount:
        return None
    calculated = None
    if reproduction.calculated_amount is not None:
        # The amount is the last step's result, with that step's provenance.
        provenances = step_provenances(reproduction.trace)
        calculated = Sourced[Money](
            value=reproduction.calculated_amount,
            provenance=provenances[-1] if provenances else ProvenanceKind.CALCULATED,
        )
    return ReproductionView(
        decision=reproduction.decision,
        month=reproduction.month,
        per_day=reproduction.per_day,
        decision_amount=Sourced[Money](
            value=reproduction.decision_amount,
            provenance=decision_provenance(decision, DecisionField.AMOUNT),
        ),
        calculated_amount=calculated,
        differs=reproduction.differs,
        missing=list(reproduction.missing),
        trace=trace_view(reproduction.trace, resolved),
    )


def stored_assessment(benefit: Benefit) -> StoredAssessment | None:
    if benefit.trace is None:
        return None
    try:
        return StoredAssessment.model_validate(benefit.trace)
    except ValidationError:
        # A trace of an older shape: the benefit is shown without it until the next
        # recomputation. The error quotes the trace's values, so only the id is logged.
        logger.warning("benefit_trace_unreadable", benefit_id=str(benefit.id))
        return None


def _traces(stored: StoredAssessment | None) -> list[Trace]:
    if stored is None:
        return []
    return [stored.assessment.trace, *(r.trace for r in stored.reproductions)]


def served_version_id(versions: Sequence[SectionVersion], day: date, label: str) -> UUID | None:
    """The wording served on `day` among a section's stored ones: a temporary wording running
    then, else the permanent one in force (as `section_version_in_force` picks it). None if there
    is none, or if two overlap: the corpus is wrong there, and the view must not fail for it, so
    the citation stays unresolved and `label` is logged."""
    in_force = [v for v in versions if v.in_force_on(day)]
    temporary = [v for v in in_force if v.temporary]
    candidates = temporary or in_force
    if len(candidates) > 1:
        logger.warning("overlapping_section_versions", section=label, day=day.isoformat())
        return None
    return candidates[0].id if candidates else None


async def resolve_citations(ctx: ViewContext, keys: set[CitationKey]) -> dict[CitationKey, UUID]:
    """The Finnish section version in force for each citation, where the corpus holds one;
    one query for all of them."""
    stored = await CorpusRepository(ctx.session).stored_wordings(
        {(statute_id, section_key) for statute_id, section_key, _ in keys}, Language.FIN
    )
    resolved: dict[CitationKey, UUID] = {}
    for key in sorted(keys):
        statute_id, section_key, month = key
        found = served_version_id(
            stored.get((statute_id, section_key), []), month, f"{statute_id} {section_key}"
        )
        if found is not None:
            resolved[key] = found
    return resolved


def _card(
    benefit: Benefit, decision: Decision | None, stored: StoredAssessment | None = None
) -> BenefitCard:
    period = None
    if benefit.period is not None:
        period = Sourced[DatePeriod](
            value=benefit.period, provenance=_period_provenance(benefit, decision, stored)
        )
    return BenefitCard(
        id=benefit.id,
        benefit_code=benefit.benefit_code,
        status=benefit.status,
        amount_monthly=amount_monthly(benefit, stored),
        period=period,
        basis=list(benefit.basis),
        rules_version=benefit.rules_version,
        latest_decision=None if decision is None else decision_summary(decision),
        updated_at=benefit.updated_at,
    )


def _benefit_item(
    benefit: Benefit,
    decision: Decision | None,
    stored: StoredAssessment | None,
    resolved: Mapping[CitationKey, UUID],
) -> BenefitItem:
    reproduction = None
    if decision is not None and stored is not None:
        compared = [r for r in stored.reproductions if r.decision.id == decision.id]
        if compared:
            reproduction = reproduction_view(compared[0], decision, resolved)
    return BenefitItem(
        **dict(_card(benefit, decision, stored)),
        trace=None if stored is None else trace_view(stored.assessment.trace, resolved),
        missing=[] if stored is None else list(stored.assessment.missing),
        reproduction=reproduction,
    )


def benefits_view(
    benefits: Sequence[Benefit],
    decisions: Sequence[Decision],
    stored: Mapping[UUID, StoredAssessment | None],
    resolved: Mapping[CitationKey, UUID],
) -> BenefitsView:
    """The view of `benefits` (in the order given) with the decisions' latest per benefit."""
    latest = latest_decisions(list(decisions))
    return BenefitsView(
        benefits=[
            _benefit_item(b, latest.get(b.benefit_code), stored.get(b.id), resolved)
            for b in benefits
        ]
    )


async def load_benefit_cards(ctx: ViewContext) -> BenefitCards:
    latest = latest_decisions(await ctx.repo(DecisionRepository).list())
    benefits = await sorted_benefits(ctx)
    return BenefitCards(benefits=[_card(b, latest.get(b.benefit_code)) for b in benefits])


async def load_benefits(ctx: ViewContext) -> BenefitsView:
    decisions = await ctx.repo(DecisionRepository).list()
    benefits = await sorted_benefits(ctx)
    stored = {benefit.id: stored_assessment(benefit) for benefit in benefits}
    keys = {key for item in stored.values() for t in _traces(item) for key in citation_keys(t)}
    return benefits_view(benefits, decisions, stored, await resolve_citations(ctx, keys))
