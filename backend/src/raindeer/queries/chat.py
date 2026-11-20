"""GET /v1/chat/threads and /v1/chat/threads/{id}: the user's chat threads (ADR-0023, task
7.13), and a stored answer as the chat stream shows it.

A thread belongs to one user and keeps the context object it started on and the agent that
answers it (ADR-0033). An assistant message shows its verified answer as claims, or a referral
from the catalog; a failed turn shows its status and no answer. Tool calls are kept with the
answer but not shown here: the stream showed them while the turn ran; the answer's `objects` are
its object cards (ADR-0023, 2026-11-10).

A What if answer also shows its simulations, each as the scenario views serve a result (a catalog
type's with the inputs the form opens with), and its AI estimates, each with its working and its
inputs' sources inline: a parameter with its own source, a section version with its statute and
label, as a claim's citation shows it.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

import structlog
from pydantic import (
    AwareDatetime,
    Field,
    NonNegativeInt,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from raindeer.commands._scenarios import ScenarioInputValue
from raindeer.corpus.finlex import page_url_of
from raindeer.db.repositories import ChatMessageRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.chat import ChatAgent, ChatAnswerContent, ChatAnswerKind
from raindeer.domain.claims import SectionCitation, TextRun
from raindeer.domain.corpus import (
    CorpusParameterSource,
    Language,
    LocatedSection,
    ParameterUnit,
    SectionKey,
    StatuteId,
)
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
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import ChatRole, ScenarioType
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.domain.values import Code, Money
from raindeer.engines.scenarios import ChangesResult, ScenarioResult
from raindeer.queries._claims import ClaimView, ClaimViews
from raindeer.queries._view import Sourced, ViewContext, ViewModel, ViewNotFoundError
from raindeer.queries.benefits import (
    CitationKey,
    TraceCorpusSource,
    TraceExternalSource,
    resolve_citations,
)
from raindeer.queries.scenarios import (
    ChangesResultView,
    ScenarioResultView,
    changes_result_view,
    result_citations,
    result_view,
)

logger = structlog.get_logger(__name__)

_INPUTS: TypeAdapter[dict[str, ScenarioInputValue]] = TypeAdapter(dict[str, ScenarioInputValue])


class Referral(ViewModel):
    # A code from docs/catalog/referrals.yaml; organisation and text come from the i18n files.
    code: Code


# --- a What if answer's simulations --------------------------------------------------------------


class CatalogSimulationView(ViewModel):
    """A catalog type's simulation: the inputs the What if form opens with, as the form sends
    them, and the result as the preview serves it (None when the stored result can't be read)."""

    kind: Literal["catalog"]
    id: UUID
    type: ScenarioType
    inputs: dict[str, ScenarioInputValue]
    result: ScenarioResultView | None


class ChangesSimulationView(ViewModel):
    """Free-form changes' simulation, which can't be saved (D7); the changes are the result's."""

    kind: Literal["changes"]
    id: UUID
    result: ChangesResultView | None


SimulationView = Annotated[
    CatalogSimulationView | ChangesSimulationView, Field(discriminator="kind")
]


# --- a What if answer's estimates ----------------------------------------------------------------


class EstimateCaseSourceView(ViewModel):
    """A value of the case file: a fact's value, or the named field of another object."""

    type: Literal["case"]
    object: ObjectRef
    field: str | None


class EstimateParameterSourceView(ViewModel):
    """A reviewed parameter as the run read it, with where it is written (as a trace's)."""

    type: Literal["parameter"]
    name: str
    value: Decimal
    unit: ParameterUnit
    valid_from: date
    valid_to: date | None
    source: Annotated[TraceCorpusSource | TraceExternalSource, Field(discriminator="kind")]


class EstimateSectionSourceView(ViewModel):
    """A section version the number is quoted in, as served on the answer's `as_of`; its label
    and statute come from the corpus."""

    type: Literal["section_version"]
    section_version_id: UUID
    statute_id: StatuteId
    section_key: SectionKey
    label: str
    heading: str | None
    language: Language
    as_of: date


class EstimateMessageSourceView(ViewModel):
    """A number the person wrote in their message of the thread."""

    type: Literal["message"]
    message_id: UUID


class EstimateSimulationSourceView(ViewModel):
    """A value of a simulation in the same answer, by its slot."""

    type: Literal["simulation"]
    simulation_id: UUID
    slot: str


EstimateSourceView = Annotated[
    EstimateCaseSourceView
    | EstimateParameterSourceView
    | EstimateSectionSourceView
    | EstimateMessageSourceView
    | EstimateSimulationSourceView,
    Field(discriminator="type"),
]


class EstimateInputView(ViewModel):
    name: str
    # In the person's language, shown in place of `name` (task 11.10a); None before it.
    label: TextRun | None
    # Exact, as a decimal string; a per cent as its source writes it.
    value: Decimal
    unit: QuantityUnit
    source: EstimateSourceView


class EstimateView(ViewModel):
    """An AI estimate (ADR-0033): its amount carries the provenance `ai_estimate`; its working
    recomputed to the cent, and every answer with one shows the notice from the i18n files."""

    id: UUID
    subject: list[TextRun]
    amount: Sourced[Money]
    unit: EstimateUnit
    inputs: list[EstimateInputView]
    # In order; each reads inputs and earlier steps by name.
    steps: list[EstimateStep]
    assumptions: list[TextRun]


class ChatAnswer(ViewModel):
    kind: ChatAnswerKind
    # Empty for a referral.
    claims: list[ClaimView]
    removed_claims: NonNegativeInt
    referral: Referral | None
    # The object cards: what the kept claims cite, then the proposals (ADR-0023, 2026-11-10).
    objects: list[ObjectRef]
    # A What if answer's results (ADR-0033); empty for the chat agent's answers.
    simulations: list[SimulationView]
    estimates: list[EstimateView]

    @model_validator(mode="after")
    def _referral_alone(self) -> Self:
        is_referral = self.kind is ChatAnswerKind.REFERRAL
        if is_referral != (self.referral is not None):
            raise ValueError("a referral answer, and only one, names its referral")
        written = self.claims or self.removed_claims or self.simulations or self.estimates
        if is_referral and written:
            raise ValueError("a referral answer has no model-written claims")
        return self


class ChatMessageView(ViewModel):
    id: UUID
    role: Literal[ChatRole.USER, ChatRole.ASSISTANT]
    status: ChatMessageStatus
    # The user's question; None on assistant messages.
    text: str | None
    # A complete assistant message's answer; None on user messages and failed turns.
    answer: ChatAnswer | None
    created_at: AwareDatetime


class ChatThreadSummary(ViewModel):
    id: UUID
    context_object: ObjectRef | None
    agent: ChatAgent
    message_count: NonNegativeInt
    created_at: AwareDatetime
    last_message_at: AwareDatetime


class ChatThreadsView(ViewModel):
    """Most recently active first."""

    threads: list[ChatThreadSummary]


class ChatThreadDetail(ViewModel):
    id: UUID
    context_object: ObjectRef | None
    agent: ChatAgent
    # Oldest first.
    messages: list[ChatMessageView]


# --- reads ---------------------------------------------------------------------------------------


async def load_threads(
    ctx: ViewContext, context: ObjectRef | None = None, agent: ChatAgent | None = None
) -> ChatThreadsView:
    """The user's threads, or those started on `context`, or those `agent` answers, most
    recently active first."""
    rows = await ctx.repo(ChatMessageRepository).threads(context, agent)
    return ChatThreadsView(
        threads=[
            ChatThreadSummary(
                id=row.thread_id,
                context_object=row.context_object,
                agent=row.agent,
                message_count=row.message_count,
                created_at=row.created_at,
                last_message_at=row.last_message_at,
            )
            for row in rows
        ]
    )


async def load_thread(ctx: ViewContext, thread_id: UUID) -> ChatThreadDetail:
    """Raises ViewNotFoundError for another user's thread or one that doesn't exist."""
    messages = await ctx.repo(ChatMessageRepository).in_thread(thread_id)
    if not messages:
        raise ViewNotFoundError(f"no chat thread {thread_id} for this user")
    return ChatThreadDetail(
        id=thread_id,
        context_object=messages[0].context_object,
        agent=messages[0].agent,
        messages=[await message_view(ctx, message) for message in messages],
    )


async def message_view(ctx: ViewContext, message: ChatMessage) -> ChatMessageView:
    content = message.content
    if message.role is ChatRole.USER:
        assert isinstance(content, str)  # held by the model's validator
        return ChatMessageView(
            id=message.id,
            role=ChatRole.USER,
            status=message.status,
            text=content,
            answer=None,
            created_at=message.created_at,
        )
    answer = await answer_view(ctx, content) if isinstance(content, ChatAnswerContent) else None
    return ChatMessageView(
        id=message.id,
        role=ChatRole.ASSISTANT,
        status=message.status,
        text=None,
        answer=answer,
        created_at=message.created_at,
    )


async def answer_view(ctx: ViewContext, content: ChatAnswerContent) -> ChatAnswer:
    """A stored answer with its claims' citations as a popover needs them, and a What if
    answer's simulations and estimates."""
    sections = {
        citation.section_version_id
        for shown in content.claims
        for citation in shown.claim.citations
        if isinstance(citation, SectionCitation)
    }
    sections.update(
        item.source.section_version_id
        for estimate in content.estimates
        for item in estimate.inputs
        if isinstance(item.source, EstimateSectionSource)
    )
    # One read for the claims' citations and the estimates' sections, one for the traces'.
    located = await CorpusRepository(ctx.session).located(sections)
    results = engine_results(content.simulations)
    keys: set[CitationKey] = set()
    for result in results:
        if result is not None:
            keys |= result_citations(result)
    resolved = await resolve_citations(ctx, keys) if keys else {}
    return chat_answer(content, results, located, resolved)


def chat_answer(
    content: ChatAnswerContent,
    results: Sequence[ScenarioResult | ChangesResult | None],
    located: Mapping[UUID, LocatedSection],
    resolved: Mapping[CitationKey, UUID],
) -> ChatAnswer:
    """The view of a stored answer from what it reads: `results` its simulations' results
    (`engine_results`), `located` the section versions its claims and estimates cite, `resolved`
    the results' trace citations (`result_citations`, as the scenario views resolve them)."""
    shown = ClaimViews(located, content.as_of).claims(content.claims, content.removed_claims)
    return ChatAnswer(
        kind=content.kind,
        claims=shown.claims,
        removed_claims=shown.removed_claims,
        referral=None if content.referral is None else Referral(code=content.referral),
        objects=list(content.objects),
        simulations=[
            _simulation_view(simulation, result, resolved)
            for simulation, result in zip(content.simulations, results, strict=True)
        ],
        estimates=[_estimate_view(e, located, content.as_of) for e in content.estimates],
    )


# --- simulations and estimates as served ---------------------------------------------------------


def engine_results(
    simulations: Sequence[Simulation],
) -> list[ScenarioResult | ChangesResult | None]:
    """Each stored result as the engine gave it; None for a result of an older shape."""
    return [_engine_result(simulation) for simulation in simulations]


def _engine_result(simulation: Simulation) -> ScenarioResult | ChangesResult | None:
    try:
        if isinstance(simulation, CatalogSimulation):
            return ScenarioResult.model_validate(simulation.result)
        return ChangesResult.model_validate(simulation.result)
    except ValidationError:
        # The error quotes the values, so only the id is logged.
        logger.warning("simulation_result_unreadable", simulation_id=str(simulation.id))
        return None


def _inputs(simulation: CatalogSimulation) -> dict[str, ScenarioInputValue]:
    try:
        return _INPUTS.validate_python(simulation.inputs)
    except ValidationError:
        logger.warning("simulation_inputs_unreadable", simulation_id=str(simulation.id))
        return {}


def _simulation_view(
    simulation: Simulation,
    result: ScenarioResult | ChangesResult | None,
    resolved: Mapping[CitationKey, UUID],
) -> SimulationView:
    if isinstance(simulation, CatalogSimulation):
        catalog = result if isinstance(result, ScenarioResult) else None
        return CatalogSimulationView(
            kind="catalog",
            id=simulation.id,
            type=simulation.type,
            inputs=_inputs(simulation),
            result=None if catalog is None else result_view(catalog, resolved),
        )
    assert isinstance(simulation, ChangesSimulation)
    changes = result if isinstance(result, ChangesResult) else None
    return ChangesSimulationView(
        kind="changes",
        id=simulation.id,
        result=None if changes is None else changes_result_view(changes, resolved),
    )


def _source_view(
    item: EstimateInput, located: Mapping[UUID, LocatedSection], as_of: date
) -> EstimateSourceView:
    source = item.source
    match source:
        case EstimateCaseSource():
            return EstimateCaseSourceView(type="case", object=source.object, field=source.field)
        case EstimateParameterSource():
            written = source.source
            shown: TraceCorpusSource | TraceExternalSource
            if isinstance(written, CorpusParameterSource):
                shown = TraceCorpusSource(
                    kind=written.kind, section_version_id=written.section_version_id
                )
            else:
                # The snapshot's path is the repository's and isn't served, as in a trace.
                shown = TraceExternalSource(
                    kind=written.kind,
                    title=written.title,
                    url=written.url,
                    page_url=page_url_of(written.url),
                    published=written.published,
                    read_on=written.read_on,
                )
            return EstimateParameterSourceView(
                type="parameter",
                name=source.name,
                value=source.value,
                unit=source.unit,
                valid_from=source.valid_from,
                valid_to=source.valid_to,
                source=shown,
            )
        case EstimateSectionSource():
            found = located[source.section_version_id]
            version = found.section_version
            return EstimateSectionSourceView(
                type="section_version",
                section_version_id=version.id,
                statute_id=found.statute_id,
                section_key=found.section_key,
                label=found.label,
                heading=version.heading,
                language=version.language,
                as_of=as_of,
            )
        case EstimateMessageSource():
            return EstimateMessageSourceView(type="message", message_id=source.message_id)
        case EstimateSimulationSource():
            return EstimateSimulationSourceView(
                type="simulation", simulation_id=source.simulation_id, slot=source.slot
            )


def _estimate_view(
    estimate: Estimate, located: Mapping[UUID, LocatedSection], as_of: date
) -> EstimateView:
    return EstimateView(
        id=estimate.id,
        subject=list(estimate.subject),
        amount=Sourced[Money](value=estimate.amount, provenance=ProvenanceKind.AI_ESTIMATE),
        unit=estimate.unit,
        inputs=[
            EstimateInputView(
                name=item.name,
                label=item.label,
                value=item.value,
                unit=item.unit,
                source=_source_view(item, located, as_of),
            )
            for item in estimate.inputs
        ],
        steps=list(estimate.steps),
        assumptions=list(estimate.assumptions),
    )
