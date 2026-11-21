"""GET /v1/benefits/{benefit_id}/lineage: how the amount on a Benefits card came about, as a graph.

The graph only arranges what other views already compute: the card, its trace and its
reproduction are `load_benefits`' (so every amount equals the one `GET /v1/benefits` serves), and
each fact's and decision's source and events are `load_provenance`'s. Nothing is calculated here
and nothing is written.

Nodes, in the order a reader follows them (the frontend sets the columns by `kind`):

    source -> fact / decision -> step -> amount, with parameter, section and external_source
    feeding the steps, and decision -> reproduction -> finding beside the amount.

Every node has a stable `id` (derived from what it stands for, so a second request returns the
same ids) and an edge says what fed what: `from_id` is used by `to_id`, `relation` names how.
A benefit the rules left no readable trace for answers with `reason` and the nodes it still has
(the amount, the objects it rests on), not with an error.
"""

from collections.abc import Sequence
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from raindeer.db.repositories import (
    DecisionRepository,
    DocumentRepository,
    FactRepository,
    FindingRepository,
)
from raindeer.db.repositories.corpus import CorpusRepository, LocatedSection
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import CalculationDiffersPayload, FindingKind, Severity
from raindeer.domain.kinds import BenefitCode, DocumentType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import BenefitStatus, DecisionStatus, FactStatus, FindingStatus
from raindeer.domain.values import DatePeriod, FactValue, Money
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.trace import ReasonCode
from raindeer.queries._items import DecisionSummary, decision_summary
from raindeer.queries._view import Sourced, ViewContext, ViewModel, ViewNotFoundError
from raindeer.queries.benefits import (
    BenefitItem,
    ReproductionView,
    TraceCorpusSource,
    TraceExternalSource,
    TraceFigure,
    TraceInputView,
    TraceParameterView,
    TraceStatute,
    TraceStepView,
    load_benefits,
)
from raindeer.queries.provenance import (
    FactSource,
    ProvenanceEvent,
    ProvenanceStep,
    load_provenance,
)

# The commands through which a user's own act makes a fact or decision count (confirm, correct,
# answer, review); the latest of them in an object's history is the event that confirmed it.
_CONFIRMING = frozenset({"confirm_fact", "correct_fact", "answer_onboarding", "review_document"})


class LineageNodeKind(StrEnum):
    SOURCE = "source"
    FACT = "fact"
    DECISION = "decision"
    PARAMETER = "parameter"
    SECTION = "section"
    EXTERNAL_SOURCE = "external_source"
    STEP = "step"
    AMOUNT = "amount"
    REPRODUCTION = "reproduction"
    FINDING = "finding"


class LineageRelation(StrEnum):
    """What `from_id` is to `to_id`."""

    # A document or an answer a fact or decision comes from.
    SOURCE_OF = "source_of"
    # An earlier fact a correction replaced.
    REPLACED_BY = "replaced_by"
    # A fact, decision or earlier step's result a step reads (`input_name` says which input).
    INPUT_OF = "input_of"
    PARAMETER_OF = "parameter_of"
    # A section or external source that states a parameter's value.
    STATES = "states"
    # A statute section or external source a step applies (`subsection` when it names one).
    RULE_OF = "rule_of"
    # The last step's result is the amount (calculated or estimated).
    RESULT_OF = "result_of"
    # The amount is the decision's; the last step is the rules' own figure for the month, shown
    # beside it.
    ESTIMATE_OF = "estimate_of"
    # The decision states the amount.
    DECIDED = "decided"
    # In the benefit's basis without feeding a step.
    BASIS_OF = "basis_of"
    # A decision recomputed by its reproduction.
    COMPARED = "compared"
    # A fact the reproduction recomputed from.
    RECOMPUTED_FROM = "recomputed_from"
    # The open finding the differing reproduction raised.
    RAISED = "raised"


class LineageReason(StrEnum):
    """Why there is little to show."""

    # No readable stored calculation (not computed yet, or of an older shape).
    NO_TRACE = "no_trace"
    # The rules refused or had nothing to calculate (`trace_reason`).
    NOT_COMPUTED = "not_computed"


class SourceNode(ViewModel):
    """Where a value reached the file. `object` is what opens: the document for a document
    source (shared by every fact and decision read from it), otherwise the fact whose provenance
    drawer tells it. `event` is the creating event of a source that isn't a document."""

    id: str
    kind: Literal[LineageNodeKind.SOURCE]
    source: FactSource
    object: ObjectRef
    document_type: DocumentType | None
    event: ProvenanceEvent | None


class FactNode(ViewModel):
    id: str
    kind: Literal[LineageNodeKind.FACT]
    object: ObjectRef
    key: str
    value: FactValue
    status: FactStatus
    provenance: ProvenanceKind
    valid_from: date | None
    valid_to: date | None
    origin: ProvenanceEvent
    # The latest confirming command of a confirmed fact; None for any other status.
    confirmed_by: ProvenanceEvent | None


class DecisionNode(ViewModel):
    id: str
    kind: Literal[LineageNodeKind.DECISION]
    object: ObjectRef
    decision: DecisionSummary
    origin: ProvenanceEvent
    # The review that confirmed it, when a user did.
    confirmed_by: ProvenanceEvent | None


class ParameterNode(TraceParameterView):
    """A rule parameter as the trace served it; `source` says where it is written."""

    id: str
    kind: Literal[LineageNodeKind.PARAMETER]


class SectionNode(ViewModel):
    """A section of a statute. `section_version_id` is what the section sheet opens; None when
    the corpus holds no wording for the month (a cited rule only)."""

    id: str
    kind: Literal[LineageNodeKind.SECTION]
    section_version_id: UUID | None
    statute_id: str | None
    section_key: str | None
    label: str | None


class ExternalSourceNode(ViewModel):
    """A source outside the corpus: a decree, an act, Kela's page (as `TraceExternalSource`)."""

    id: str
    kind: Literal[LineageNodeKind.EXTERNAL_SOURCE]
    title: str
    url: str
    page_url: str | None
    published: date
    read_on: date


class StepNode(ViewModel):
    id: str
    kind: Literal[LineageNodeKind.STEP]
    # An i18n key such as `housing_allowance.accepted_costs`.
    code: str
    # 1 for the first step of the calculation.
    position: int
    inputs: list[TraceInputView]
    result: TraceFigure


class AmountNode(ViewModel):
    """The card's amount and period, as `GET /v1/benefits` serves them."""

    id: str
    kind: Literal[LineageNodeKind.AMOUNT]
    object: ObjectRef
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Sourced[Money] | None
    period: Sourced[DatePeriod] | None


class ReproductionNode(ViewModel):
    """The latest decision recomputed for the first month of its period (the reproduction)."""

    id: str
    kind: Literal[LineageNodeKind.REPRODUCTION]
    decision: ObjectRef
    month: date
    per_day: bool
    decision_amount: Sourced[Money]
    calculated_amount: Sourced[Money] | None
    differs: bool
    missing: list[str]


class FindingNode(ViewModel):
    id: str
    kind: Literal[LineageNodeKind.FINDING]
    object: ObjectRef
    finding_kind: FindingKind
    severity: Severity
    status: FindingStatus


type LineageNode = Annotated[
    SourceNode
    | FactNode
    | DecisionNode
    | ParameterNode
    | SectionNode
    | ExternalSourceNode
    | StepNode
    | AmountNode
    | ReproductionNode
    | FindingNode,
    Field(discriminator="kind"),
]


class LineageEdge(ViewModel):
    from_id: str
    to_id: str
    relation: LineageRelation
    # The name of the step input this edge feeds (`input_of`).
    input_name: str | None
    # The subsection a step applies (`rule_of`).
    subsection: int | None


class LineageView(ViewModel):
    benefit_id: UUID
    benefit_code: BenefitCode
    status: BenefitStatus
    # The month the trace calculates; None without a trace.
    month: date | None
    rules_version: str
    reason: LineageReason | None
    trace_reason: ReasonCode | None
    # The documented assumptions that applied (i18n keys).
    assumptions: list[Assumption]
    # Sources first, the amount among the last; steps in calculation order.
    nodes: list[LineageNode]
    edges: list[LineageEdge]


async def load_lineage(ctx: ViewContext, benefit_id: UUID) -> LineageView:
    """The lineage of one benefit's amount; ViewNotFoundError for a benefit the user doesn't
    have (another user's looks the same)."""
    benefits = (await load_benefits(ctx)).benefits
    item = next((b for b in benefits if b.id == benefit_id), None)
    if item is None:
        raise ViewNotFoundError(f"no benefit {benefit_id}")
    return await _Graph(ctx, item).build()


def _refs(item: BenefitItem) -> list[ObjectRef]:
    """The objects the amount rests on: the card's basis, then what the reproduction read."""
    refs = list(item.basis)
    if item.trace is not None:
        refs += [s for step in item.trace.steps for i in step.inputs for s in i.sources]
    if item.reproduction is not None:
        refs.append(item.reproduction.decision)
        refs += [
            s for step in item.reproduction.trace.steps for i in step.inputs for s in i.sources
        ]
    return list(dict.fromkeys(refs))


def _confirmed_by(step: ProvenanceStep) -> ProvenanceEvent | None:
    # A replaced fact's later events are the ones that replaced it, so only a current one answers.
    if step.status not in (FactStatus.CONFIRMED.value, DecisionStatus.ACTIVE.value):
        return None
    confirming = [e for e in step.history if e.command in _CONFIRMING]
    if confirming:
        return confirming[-1]
    return step.origin if step.origin.command in _CONFIRMING else None


def _same_value(left: object, right: object) -> bool:
    # `True == 1` in Python; a flag must not link to a count.
    return type(left) is type(right) and left == right


class _Graph:
    def __init__(self, ctx: ViewContext, item: BenefitItem) -> None:
        self.ctx = ctx
        self.item = item
        self.nodes: dict[str, LineageNode] = {}
        self.edges: dict[tuple[str, str, LineageRelation, str | None, int | None], LineageEdge] = {}
        # The node id each case-file object stands for, None where it can't be shown.
        self.objects: dict[ObjectRef, str | None] = {}
        self.located: dict[UUID, LocatedSection] = {}
        self.documents: dict[UUID, DocumentType | None] = {}

    async def build(self) -> LineageView:
        item = self.item
        await self._load_sections()
        for ref in _refs(item):
            await self._object(ref)
        last_step = self._steps()
        amount_id = self._amount()
        self._basis(amount_id, last_step)
        await self._reproduction()
        trace = item.trace
        reason = None
        if trace is None:
            reason = LineageReason.NO_TRACE
        elif trace.reason is not None or not trace.steps:
            reason = LineageReason.NOT_COMPUTED
        return LineageView(
            benefit_id=item.id,
            benefit_code=item.benefit_code,
            status=item.status,
            month=None if trace is None else trace.month,
            rules_version=item.rules_version,
            reason=reason,
            trace_reason=None if trace is None else trace.reason,
            assumptions=[] if trace is None else list(trace.assumptions),
            # An object that couldn't be shown leaves no edge behind.
            nodes=list(self.nodes.values()),
            edges=[
                e for e in self.edges.values() if e.from_id in self.nodes and e.to_id in self.nodes
            ],
        )

    # -- helpers -------------------------------------------------------------------------

    def _add(self, node: LineageNode) -> str:
        self.nodes.setdefault(node.id, node)
        return node.id

    def _edge(
        self,
        from_id: str | None,
        to_id: str | None,
        relation: LineageRelation,
        *,
        input_name: str | None = None,
        subsection: int | None = None,
    ) -> None:
        if from_id is None or to_id is None:
            return
        key = (from_id, to_id, relation, input_name, subsection)
        self.edges.setdefault(
            key,
            LineageEdge(
                from_id=from_id,
                to_id=to_id,
                relation=relation,
                input_name=input_name,
                subsection=subsection,
            ),
        )

    # -- the amount, the objects it rests on ---------------------------------------------

    def _amount(self) -> str:
        item = self.item
        return self._add(
            AmountNode(
                id="amount",
                kind=LineageNodeKind.AMOUNT,
                object=ObjectRef(type=ObjectType.BENEFIT, id=item.id),
                benefit_code=item.benefit_code,
                status=item.status,
                amount_monthly=item.amount_monthly,
                period=item.period,
            )
        )

    async def _object(self, ref: ObjectRef) -> str | None:
        if ref in self.objects:
            return self.objects[ref]
        shown: str | None = None
        if ref.type in (ObjectType.FACT, ObjectType.DECISION):
            try:
                provenance = await load_provenance(self.ctx, ref.type, ref.id)
            except ViewNotFoundError:
                provenance = None
            if provenance is not None:
                shown = await self._chain(ref.type, provenance.chain)
        self.objects[ref] = shown
        return shown

    async def _chain(self, type: ObjectType, chain: Sequence[ProvenanceStep]) -> str | None:
        """The object's node and, for a fact, the facts it replaced (newest first)."""
        later: str | None = None
        first: str | None = None
        for step in chain:
            node_id = await self._step_node(type, step)
            if node_id is None:
                break
            first = first or node_id
            self._edge(node_id, later, LineageRelation.REPLACED_BY)
            later = node_id
        return first

    async def _step_node(self, type: ObjectType, step: ProvenanceStep) -> str | None:
        ref = ObjectRef(type=type, id=step.id)
        if type is ObjectType.FACT:
            fact = await self.ctx.repo(FactRepository).get(step.id)
            if fact is None:
                return None
            node_id = self._add(
                FactNode(
                    id=f"fact:{fact.id}",
                    kind=LineageNodeKind.FACT,
                    object=ref,
                    key=fact.key,
                    value=fact.value,
                    status=fact.status,
                    provenance=fact.source_type,
                    valid_from=fact.valid_from,
                    valid_to=fact.valid_to,
                    origin=step.origin,
                    confirmed_by=_confirmed_by(step),
                )
            )
        else:
            decision = await self.ctx.repo(DecisionRepository).get(step.id)
            if decision is None:
                return None
            node_id = self._add(
                DecisionNode(
                    id=f"decision:{decision.id}",
                    kind=LineageNodeKind.DECISION,
                    object=ref,
                    decision=decision_summary(decision),
                    origin=step.origin,
                    confirmed_by=_confirmed_by(step),
                )
            )
        self._edge(await self._source(step, ref), node_id, LineageRelation.SOURCE_OF)
        return node_id

    async def _source(self, step: ProvenanceStep, ref: ObjectRef) -> str:
        document = step.source_object
        if document is not None:
            if document.id not in self.documents:
                row = await self.ctx.repo(DocumentRepository).get(document.id)
                self.documents[document.id] = None if row is None else row.type
            return self._add(
                SourceNode(
                    id=f"document:{document.id}",
                    kind=LineageNodeKind.SOURCE,
                    source=step.source or FactSource.DOCUMENT,
                    object=document,
                    document_type=self.documents[document.id],
                    event=None,
                )
            )
        return self._add(
            SourceNode(
                id=f"source:{ref.id}",
                kind=LineageNodeKind.SOURCE,
                source=step.source or FactSource.UNKNOWN,
                object=ref,
                document_type=None,
                event=step.origin,
            )
        )

    # -- the calculation -----------------------------------------------------------------

    async def _load_sections(self) -> None:
        trace = self.item.trace
        if trace is None:
            return
        ids = {
            p.source.section_version_id
            for step in trace.steps
            for p in step.parameters
            if isinstance(p.source, TraceCorpusSource)
        }
        ids |= {
            r.section_version_id
            for step in trace.steps
            for r in step.rules
            if isinstance(r, TraceStatute) and r.section_version_id is not None
        }
        self.located = await CorpusRepository(self.ctx.session).located(ids)

    def _section(
        self, version_id: UUID | None, statute_id: str | None = None, section_key: str | None = None
    ) -> str:
        found = None if version_id is None else self.located.get(version_id)
        node_id = f"section:{version_id}" if version_id else f"section:{statute_id}:{section_key}"
        return self._add(
            SectionNode(
                id=node_id,
                kind=LineageNodeKind.SECTION,
                section_version_id=version_id,
                statute_id=statute_id or (None if found is None else found.statute_id),
                section_key=section_key or (None if found is None else found.section_key),
                label=None if found is None else found.label,
            )
        )

    def _external(self, source: TraceExternalSource) -> str:
        return self._add(
            ExternalSourceNode(
                id=f"external:{source.url}",
                kind=LineageNodeKind.EXTERNAL_SOURCE,
                title=source.title,
                url=source.url,
                page_url=source.page_url,
                published=source.published,
                read_on=source.read_on,
            )
        )

    def _parameter(self, parameter: TraceParameterView) -> str:
        node_id = self._add(
            ParameterNode(
                id=f"parameter:{parameter.name}:{parameter.valid_from.isoformat()}",
                kind=LineageNodeKind.PARAMETER,
                **parameter.model_dump(),
            )
        )
        source = parameter.source
        if isinstance(source, TraceExternalSource):
            origin = self._external(source)
        else:
            origin = self._section(source.section_version_id)
        self._edge(origin, node_id, LineageRelation.STATES)
        return node_id

    def _steps(self) -> str | None:
        """The step nodes and what feeds them; returns the last step's id."""
        trace = self.item.trace
        if trace is None:
            return None
        ids: list[str] = []
        for position, step in enumerate(trace.steps, start=1):
            step_id = self._add(
                StepNode(
                    id=f"step:{position}:{step.code}",
                    kind=LineageNodeKind.STEP,
                    code=step.code,
                    position=position,
                    inputs=step.inputs,
                    result=step.result,
                )
            )
            self._step_feeds(step, step_id, trace.steps[: position - 1], ids)
            ids.append(step_id)
        return ids[-1] if ids else None

    def _step_feeds(
        self,
        step: TraceStepView,
        step_id: str,
        earlier: list[TraceStepView],
        earlier_ids: list[str],
    ) -> None:
        for item_input in step.inputs:
            if item_input.sources:
                for source in item_input.sources:
                    self._edge(
                        self.objects.get(source),
                        step_id,
                        LineageRelation.INPUT_OF,
                        input_name=item_input.name,
                    )
                continue
            # No case-file object: the value is an earlier step's result, the nearest with it.
            for before, before_id in zip(reversed(earlier), reversed(earlier_ids), strict=True):
                if _same_value(before.result.value, item_input.value.value):
                    self._edge(
                        before_id, step_id, LineageRelation.INPUT_OF, input_name=item_input.name
                    )
                    break
        for parameter in step.parameters:
            self._edge(self._parameter(parameter), step_id, LineageRelation.PARAMETER_OF)
        for rule in step.rules:
            if isinstance(rule, TraceStatute):
                origin = self._section(rule.section_version_id, rule.statute_id, rule.section_key)
                self._edge(origin, step_id, LineageRelation.RULE_OF, subsection=rule.subsection)
            else:
                self._edge(self._external(rule), step_id, LineageRelation.RULE_OF)

    def _basis(self, amount_id: str, last_step: str | None) -> None:
        item = self.item
        provenance = None if item.amount_monthly is None else item.amount_monthly.provenance
        stated = provenance in (ProvenanceKind.DOCUMENT, ProvenanceKind.USER)
        if last_step is not None:
            relation = LineageRelation.ESTIMATE_OF if stated else LineageRelation.RESULT_OF
            self._edge(last_step, amount_id, relation)
        has_output = {e.from_id for e in self.edges.values()}
        for index, ref in enumerate(item.basis):
            node_id = self.objects.get(ref)
            if node_id is None or node_id in has_output:
                continue
            first_decision = index == 0 and ref.type is ObjectType.DECISION and stated
            self._edge(
                node_id,
                amount_id,
                LineageRelation.DECIDED if first_decision else LineageRelation.BASIS_OF,
            )

    # -- the reproduction ------------------------------------------------------------------

    async def _reproduction(self) -> None:
        reproduction: ReproductionView | None = self.item.reproduction
        if reproduction is None:
            return
        node_id = self._add(
            ReproductionNode(
                id=f"reproduction:{reproduction.decision.id}",
                kind=LineageNodeKind.REPRODUCTION,
                decision=reproduction.decision,
                month=reproduction.month,
                per_day=reproduction.per_day,
                decision_amount=reproduction.decision_amount,
                calculated_amount=reproduction.calculated_amount,
                differs=reproduction.differs,
                missing=reproduction.missing,
            )
        )
        self._edge(self.objects.get(reproduction.decision), node_id, LineageRelation.COMPARED)
        read = [s for step in reproduction.trace.steps for i in step.inputs for s in i.sources]
        for source in dict.fromkeys(read):
            if source != reproduction.decision:
                self._edge(self.objects.get(source), node_id, LineageRelation.RECOMPUTED_FROM)
        finding = await self._open_finding(reproduction)
        self._edge(node_id, finding, LineageRelation.RAISED)

    async def _open_finding(self, reproduction: ReproductionView) -> str | None:
        """The open `calculation_differs` finding for this decision and month, if any."""
        if not reproduction.differs:
            return None
        findings = await self.ctx.repo(FindingRepository).list_of_kind(
            FindingKind.CALCULATION_DIFFERS
        )
        for finding in findings:
            payload = finding.payload
            if (
                finding.status is FindingStatus.NEW
                and isinstance(payload, CalculationDiffersPayload)
                and payload.decision == reproduction.decision
                and payload.month == reproduction.month
            ):
                return self._add(
                    FindingNode(
                        id=f"finding:{finding.id}",
                        kind=LineageNodeKind.FINDING,
                        object=ObjectRef(type=ObjectType.FINDING, id=finding.id),
                        finding_kind=finding.kind,
                        severity=finding.severity,
                        status=finding.status,
                    )
                )
        return None
