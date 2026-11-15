"""The chat agent: one question about the case file, answered with verified claims (ADR-0023,
ADR-0024, task 7.13).

A turn, after `post_chat_message` stored the question:
1. The scope check (`chat_route` on the small alias) reads the question, the thread's earlier
   questions and the kind of object in view. Out of scope, the answer is the referral alone.
2. The code loads the object in view and its related objects through the read tools, so the
   model starts from them and a claim may cite them.
3. The tool loop (`chat_answer` on the explain alias): read tools, corpus tools and the command
   tools listed below, until the model answers in prose.
4. One structured call over the same conversation writes that answer as claims.
5. The verifier checks and judges every claim; only `supported` ones are shown.
`run_turn` then records the outcome through `record_chat_answer`, under the turn's correlation
id: the answer, the referral, or the failure's code (`record_turn`, which the What if assistant's
turn shares, ADR-0033). No transaction is open while a model answers.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Any, Final, Self
from uuid import UUID, uuid5

import structlog
from pydantic import BaseModel, ConfigDict, Field, model_validator

from raindeer.agents.claims import CheckedClaim, ModelClaim, RunEvidence
from raindeer.agents.explainer import LANGUAGE_NAMES, corpus_language
from raindeer.agents.handles import Handles
from raindeer.agents.referrals import load_referrals
from raindeer.agents.runtime import AgentRun, AgentRunError, ToolCallRecord, run_agent
from raindeer.agents.tools import (
    CORPUS_TOOLS,
    READ_TOOLS,
    DecisionArguments,
    DocumentArguments,
    DraftArguments,
    NoArguments,
    Tool,
    ToolContext,
    command_tool,
    redacted,
)
from raindeer.agents.verifier import ClaimOutcome, claim_text, load_slot_sources, verify_claims
from raindeer.commands._explanations import explained_as_of
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.commands.record_chat_answer import CHAT_AGENT
from raindeer.corpus.tools import Reranker
from raindeer.db.repositories import ChatMessageRepository, DecisionRepository
from raindeer.db.repositories.case_file import CASE_REPOSITORIES
from raindeer.domain.chat import (
    MAX_ANSWER_CLAIMS,
    ChatAnswerContent,
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.claims import ObjectCitation, ShownClaim
from raindeer.domain.kinds import ChatRole, Locale
from raindeer.domain.models import ChatMessage, Deadline, Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.domain.values import Code
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import (
    BUDGET_EXCEEDED,
    EgressRefusedError,
    ModelRequestError,
    ModelUnavailableError,
    StructuredOutputError,
)
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load
from raindeer.queries._view import ViewContext, ViewNotFoundError, open_view

logger = structlog.get_logger(__name__)

ROUTE_PROMPT: Final = ("chat_route", "v1")
ANSWER_PROMPT: Final = ("chat_answer", "v3")
# The thread's messages before the question that go to the model (ADR-0023).
HISTORY: Final = 10
STEP_LIMIT: Final = 6
# The command tools chat offers; `generate_draft_text` queues the drafter (task 7.14).
# Not `add_obligation` or `answer_onboarding`: their proposals would store a date or an amount
# the model wrote (AGENTS rule 1), an open owner decision since task 7.6 (STATUS.md).
CHAT_COMMANDS: Final = (
    "create_draft",
    "discard_draft",
    "dismiss_deadline",
    "generate_draft_text",
    "track_deadline",
    "update_draft_fields",
)
_TOOLS: Final[dict[str, Tool[Any]]] = {tool.name: tool for tool in (*READ_TOOLS, *CORPUS_TOOLS)}
# How the scope check names the object in view.
_IN_VIEW: Final = {
    ObjectType.DOCUMENT: "a document",
    ObjectType.DECISION: "a Kela decision",
    ObjectType.BENEFIT: "a benefit",
    ObjectType.FACT: "a fact in the case file",
    ObjectType.DEADLINE: "a deadline",
    ObjectType.OBLIGATION: "a recurring obligation",
    ObjectType.FINDING: "a finding in the inbox",
    ObjectType.SCENARIO: "a scenario",
    ObjectType.DRAFT: "a draft",
}


class ModelRoute(BaseModel):
    """The scope check's structured answer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    in_scope: bool
    referral: Code | None = None

    @model_validator(mode="after")
    def _referral_from_the_catalog(self) -> Self:
        if self.in_scope != (self.referral is None):
            raise ValueError("out of scope names one referral, in scope none")
        if self.referral is not None and self.referral not in load_referrals().codes():
            raise ValueError("the referral is not in the catalog")
        return self


class ModelChatAnswer(BaseModel):
    """The chat agent's answer as claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claims: list[ModelClaim] = Field(min_length=1, max_length=MAX_ANSWER_CLAIMS)


class ContextGoneError(LookupError):
    """The object in view, or a thread's message, is no longer the user's."""


@dataclass(frozen=True)
class ChatModels:
    llm: LlmClient
    # The corpus search's query embedding and reranking.
    embedder: Embedder
    reranker: Reranker


@dataclass(frozen=True)
class ChatTurn:
    """One turn: the stored question, and the assistant message id the stream announced."""

    user_id: UUID
    question_id: UUID
    message_id: UUID
    correlation_id: UUID
    locale: Locale
    today: date


type OnStatus = Callable[[ChatStatus], Awaitable[None]]
type OnTool = Callable[[ChatToolCall], Awaitable[None]]


@dataclass(frozen=True)
class ChatEvents:
    """What the stream hears of a running turn."""

    status: OnStatus
    tool: OnTool


@dataclass(frozen=True)
class Answered:
    content: ChatAnswerContent
    # The judge's alias, when claims were judged.
    verifier_alias: Alias | None
    # One per written claim (tracing and the eval).
    outcomes: tuple[ClaimOutcome, ...] = ()
    # What the turn read, for an answer; the agent eval checks the shown citations against it
    # (task 7.16).
    evidence: RunEvidence | None = None


@dataclass(frozen=True)
class RecordedTurn:
    # As judged, before its section citations were stored: views read the stored message.
    outcome: ChatAnswerContent | ChatFailure
    tool_calls: tuple[ChatToolCall, ...]
    claim_outcomes: tuple[ClaimOutcome, ...] = ()
    evidence: RunEvidence | None = None


@cache
def route_prompt() -> Prompt:
    return load(*ROUTE_PROMPT)


@cache
def answer_prompt() -> Prompt:
    return load(*ANSWER_PROMPT)


def chat_tools(services: CommandServices) -> tuple[Tool[Any], ...]:
    commands = tuple(command_tool(services.registry.get(name)) for name in CHAT_COMMANDS)
    return (*READ_TOOLS, *CORPUS_TOOLS, *commands)


# --- the turn ------------------------------------------------------------------------------------


async def run_turn(
    services: CommandServices, models: ChatModels, turn: ChatTurn, events: ChatEvents
) -> RecordedTurn:
    """Answer the question and record the outcome. A model or agent failure is recorded as
    `failed` with its code; anything else is recorded as `agent_failed` and raised."""

    async def answer(heard: ChatEvents) -> Answered:
        return await answer_question(services, models, turn, heard)

    recorded = await record_turn(services, turn, events, answer)
    if recorded.answered is None:
        return RecordedTurn(recorded.outcome, recorded.tool_calls)
    answered = recorded.answered
    return RecordedTurn(answered.content, recorded.tool_calls, answered.outcomes, answered.evidence)


@dataclass(frozen=True)
class TurnRecord[A: Answered]:
    """What `record_turn` stored: the answer or the failure, the turn's tool calls, and the
    answer as the agent gave it (None for a failure)."""

    outcome: ChatAnswerContent | ChatFailure
    tool_calls: tuple[ChatToolCall, ...]
    answered: A | None = None


async def record_turn[A: Answered](
    services: CommandServices,
    turn: ChatTurn,
    events: ChatEvents,
    answer: Callable[[ChatEvents], Awaitable[A]],
    *,
    actor: str = CHAT_AGENT,
) -> TurnRecord[A]:
    """Run `answer` and record its outcome through `record_chat_answer` as system `actor`: the
    turn of either chat agent (ADR-0033). A model or agent failure is recorded as `failed` with
    its code; anything else is recorded as `agent_failed` and raised."""
    calls: list[ChatToolCall] = []

    async def on_tool(call: ChatToolCall) -> None:
        calls.append(call)
        await events.tool(call)

    failure: ChatErrorCode | None = None
    answered: A | None = None
    try:
        answered = await answer(ChatEvents(status=events.status, tool=on_tool))
    except ModelUnavailableError:
        failure = ChatErrorCode.MODEL_UNAVAILABLE
    except ModelRequestError as error:
        spent = error.reason == BUDGET_EXCEEDED
        failure = ChatErrorCode.BUDGET_EXCEEDED if spent else ChatErrorCode.AGENT_FAILED
    except (AgentRunError, StructuredOutputError, EgressRefusedError, ContextGoneError):
        failure = ChatErrorCode.AGENT_FAILED
    except Exception:
        failed = ChatFailure(error=ChatErrorCode.AGENT_FAILED)
        await _record(services, turn, failed, calls, None, actor)
        raise
    if answered is None:
        assert failure is not None
        logger.warning(
            "chat.turn_failed", error=failure.value, correlation_id=str(turn.correlation_id)
        )
        recorded = ChatFailure(error=failure)
        await _record(services, turn, recorded, calls, None, actor)
        return TurnRecord(recorded, tuple(calls))
    try:
        await _record(services, turn, answered.content, calls, answered.verifier_alias, actor)
    except Exception:
        # The refused answer wasn't committed, so the turn's key is free for its failure: a
        # turn always ends with a stored message (task 7.13 review).
        failed = ChatFailure(error=ChatErrorCode.AGENT_FAILED)
        await _record(services, turn, failed, calls, None, actor)
        raise
    return TurnRecord(answered.content, tuple(calls), answered)


async def _record(
    services: CommandServices,
    turn: ChatTurn,
    outcome: ChatAnswerContent | ChatFailure,
    calls: Sequence[ChatToolCall],
    verifier_alias: Alias | None,
    actor: str,
) -> None:
    input = {
        "message_id": str(turn.message_id),
        "question_id": str(turn.question_id),
        "outcome": outcome.model_dump(mode="json"),
        "tool_calls": [call.model_dump(mode="json") for call in calls],
        "verifier_alias": None if verifier_alias is None else verifier_alias.value,
    }
    await dispatch(
        services,
        "record_chat_answer",
        input,
        actor=Actor.system(actor),
        user_id=turn.user_id,
        # One answer per question, also when the recording is retried.
        idempotency_key=uuid5(turn.question_id, "answer"),
        correlation_id=turn.correlation_id,
    )


# --- the answer ----------------------------------------------------------------------------------


async def answer_question(
    services: CommandServices, models: ChatModels, turn: ChatTurn, events: ChatEvents
) -> Answered:
    """Raises ContextGoneError, AgentRunError, StructuredOutputError and the model errors."""
    await events.status(ChatStatus.THINKING)
    question, history = await _thread(services, turn)
    referral = await _route(models.llm, turn, question, history)
    if referral is not None:
        content = ChatAnswerContent(
            kind=ChatAnswerKind.REFERRAL, referral=referral, as_of=turn.today
        )
        return Answered(content, None)

    await events.status(ChatStatus.SEARCHING)
    context = await _context(services, turn.user_id, question.context_object)
    as_of = context.as_of or turn.today
    ctx = ToolContext(
        services=services,
        embedder=models.embedder,
        reranker=models.reranker,
        agent=CHAT_AGENT,
        user_id=turn.user_id,
        turn_id=turn.question_id,
        correlation_id=turn.correlation_id,
        as_of=as_of,
        language=corpus_language(turn.locale),
        handles=Handles(),
    )
    loaded = [await _TOOLS[name].run(ctx, arguments) for name, arguments in context.lookups]
    if any(output.error is not None for output in loaded):
        raise ContextGoneError("the object in view is gone")
    prompt = answer_prompt()
    system, instruction = prompt.render(language=LANGUAGE_NAMES[turn.locale])
    messages = [
        system,
        *(Message("user", output.text) for output in loaded),
        *await _history_messages(history),
        Message("user", await redacted(question.content_text)),
    ]

    async def on_call(record: ToolCallRecord) -> None:
        await events.tool(_tool_call(record))

    run = AgentRun(
        alias=prompt.alias,
        prompt=prompt.context(),
        tools=chat_tools(services),
        context=ctx,
        step_limit=STEP_LIMIT,
        temperature=prompt.temperature,
    )
    result = await run_agent(models.llm, run, messages, on_tool_call=on_call)
    evidence = result.evidence
    for output in loaded:
        evidence.add(output)

    written = await models.llm.structured(
        prompt.alias,
        [
            *result.conversation,
            Message("assistant", await redacted(result.text)),
            Message("user", await redacted(str(instruction.content))),
        ],
        ModelChatAnswer,
        prompt.context(str(turn.correlation_id)),
        temperature=prompt.temperature,
    )
    await events.status(ChatStatus.CHECKING)
    sources = await load_slot_sources(services, turn.user_id, evidence, subject=context.subject)
    claims = written.output.claims
    verification = await verify_claims(
        models.llm,
        claims,
        evidence,
        ctx.handles,
        sources,
        correlation_id=str(turn.correlation_id),
    )
    logger.info(
        "chat.verified",
        correlation_id=str(turn.correlation_id),
        steps=result.steps,
        tool_calls=len(result.tool_calls),
        written=len(claims),
        kept=len(verification.kept),
    )
    content = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=tuple(_shown(claim) for claim in verification.kept),
        removed_claims=len(claims) - len(verification.kept),
        objects=_cards(verification.kept, result.tool_calls, question.context_object),
        as_of=as_of,
    )
    # The judge's alias names the stored citations' verifier: only when a claim was kept.
    alias = verification.alias if verification.kept else None
    return Answered(content, alias, verification.outcomes, evidence)


@dataclass(frozen=True)
class _Question:
    content_text: str
    context_object: ObjectRef | None


async def _thread(services: CommandServices, turn: ChatTurn) -> tuple[_Question, list[ChatMessage]]:
    """The question and up to HISTORY messages of its thread before it, in one short read."""
    try:
        async with open_view(services, turn.user_id) as view:
            messages = view.repo(ChatMessageRepository)
            question = await messages.get(turn.question_id)
            if question is None or not isinstance(question.content, str):
                raise ContextGoneError("the question is gone")
            thread = await messages.in_thread(question.thread_id)
    except ViewNotFoundError:
        raise ContextGoneError("the user is gone") from None
    earlier = [m for m in thread if m.id < question.id]
    return _Question(question.content, question.context_object), earlier[-HISTORY:]


async def _route(
    llm: LlmClient, turn: ChatTurn, question: _Question, history: Sequence[ChatMessage]
) -> str | None:
    """The referral code for an out-of-scope question; None in scope."""
    prompt = route_prompt()
    context = question.context_object
    in_view = "nothing in particular" if context is None else _IN_VIEW[context.type]
    system, instruction = prompt.render(context=in_view)
    earlier = [
        Message("user", await redacted(f"Earlier question: {m.content}"))
        for m in history
        if m.role is ChatRole.USER and isinstance(m.content, str)
    ]
    messages = [
        system,
        Message("user", await redacted(str(instruction.content))),
        *earlier,
        Message("user", await redacted(f"Question: {question.content_text}")),
    ]
    result = await llm.structured(
        prompt.alias,
        messages,
        ModelRoute,
        prompt.context(str(turn.correlation_id)),
        temperature=prompt.temperature,
    )
    return result.output.referral


@dataclass(frozen=True)
class _Context:
    # The read tools that load the object in view and its related objects, in order.
    lookups: tuple[tuple[str, BaseModel], ...] = ()
    # The day its law is read as of: a letter's period start or decision date.
    as_of: date | None = None
    # The decision a decision slot without a ref reads.
    subject: UUID | None = None


async def _context(services: CommandServices, user_id: UUID, ref: ObjectRef | None) -> _Context:
    """Which lookups load the object in view, from the stored object, in one short read. A
    finding or a scenario has no read tool yet: nothing is loaded for it."""
    if ref is None:
        return _Context()
    try:
        async with open_view(services, user_id) as view:
            found = await view.repo(CASE_REPOSITORIES[ref.type]).get(ref.id)
            decision = await _decision_of(view, found)
    except ViewNotFoundError:
        raise ContextGoneError("the user is gone") from None
    if found is None:
        raise ContextGoneError(f"no {ref.type.value} in view")
    lookups: list[tuple[str, BaseModel]] = []
    match ref.type:
        case ObjectType.DOCUMENT:
            lookups.append(("get_document", DocumentArguments(document_id=ref.id)))
        case ObjectType.DRAFT:
            lookups.append(("get_draft", DraftArguments(draft_id=ref.id)))
        case ObjectType.DEADLINE if decision is None:
            lookups.append(("list_deadlines", NoArguments()))
        case ObjectType.OBLIGATION:
            lookups.append(("list_deadlines", NoArguments()))
        case ObjectType.FACT:
            lookups.append(("list_facts", NoArguments()))
        case ObjectType.BENEFIT:
            lookups.append(("list_benefits", NoArguments()))
    if decision is not None:
        # A decision's own lookup returns its deadlines too.
        lookups.append(("get_decision", DecisionArguments(decision_id=decision.id)))
    return _Context(
        lookups=tuple(lookups),
        as_of=None if decision is None else explained_as_of(decision),
        subject=None if decision is None else decision.id,
    )


async def _decision_of(view: ViewContext, found: object) -> Decision | None:
    """The decision the object in view is, or comes from: a deadline's or a draft's source."""
    match found:
        case Decision():
            return found
        case Deadline(source_decision_id=UUID() as decision_id):
            return await view.repo(DecisionRepository).get(decision_id)
        case Draft(source_object=ObjectRef(type=ObjectType.DECISION, id=decision_id)):
            return await view.repo(DecisionRepository).get(decision_id)
    return None


async def _history_messages(history: Sequence[ChatMessage]) -> list[Message]:
    """Earlier questions and answers, redacted: an answer as its shown claims with their values,
    a referral by its code. A failed turn's answer is left out."""
    messages: list[Message] = []
    for message in history:
        content = message.content
        if message.role is ChatRole.USER and isinstance(content, str):
            messages.append(Message("user", await redacted(content)))
        elif message.status is ChatMessageStatus.COMPLETE and isinstance(
            content, ChatAnswerContent
        ):
            if content.referral is not None:
                text = f"[referred to: {content.referral}]"
            else:
                text = " ".join(claim_text(s.claim, s.slots) for s in content.claims)
            if text:
                messages.append(Message("assistant", await redacted(text)))
    return messages


def _tool_call(record: ToolCallRecord) -> ChatToolCall:
    return ChatToolCall(
        position=record.position, name=record.name, objects=record.objects, error=record.error
    )


def _cards(
    kept: Sequence[CheckedClaim], records: Sequence[ToolCallRecord], in_view: ObjectRef | None
) -> tuple[ObjectRef, ...]:
    """The answer's object cards (task A.6): the objects its kept claims cite, then the findings
    the loop's tools returned (an agent's proposal, accepted from its card), once each in order.
    Not every object a tool read: a list tool returns the whole case file. Not the object in
    view either, which the page already shows."""
    cards: dict[ObjectRef, None] = {}
    for checked in kept:
        for citation in checked.claim.citations:
            if isinstance(citation, ObjectCitation):
                cards.setdefault(citation.object)
    for record in records:
        for ref in record.objects:
            if ref.type is ObjectType.FINDING:
                cards.setdefault(ref)
    return tuple(ref for ref in cards if ref != in_view)


def _shown(claim: CheckedClaim) -> ShownClaim:
    return ShownClaim(claim=claim.claim, slots=claim.slots)
