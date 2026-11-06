"""The real agents behind the agent eval's `Agents` (task 7.16).

Each case runs the app's own path on its seeded case file, on the persona's seed day:
- a question is stored with `post_chat_message` and answered by `run_turn`, as `POST /v1/chat`
  does; the answer is stored too;
- a golden decision's explanation is requested with `request_explanation` and explained by
  `explain` on the day the explanation job would cite it;
- a draft case is started with `create_draft`, its choices and `generate_draft_text`, then
  written by `draft_text`;
- a labelled claim is judged by the verifier's `judge`, its sources read by the agents' own read
  tools (`get_section`, `get_decision`, `list_deadlines`, `get_document`), so the judge reads what
  it reads in a run.

`client_for(key)` gives each case its own client (one cassette per case); keys are
`answer/<question id>`, `explain/<case>`, `draft/<case>` and `judge/<claim id>`.

The explanation and the draft text are recorded with the jobs' own steps (`record_explanation`,
`record_draft_text`), so a run the app would refuse to store shows nothing here either.

A spent budget or an unavailable model stops the whole eval (`ModelsStoppedError`), as in the
extraction eval (task 7.4b): it is no case's failure. Another refused request fails the case with
the code the app records (`agent_failed` for a chat turn, `models_unavailable` for an explanation
or a draft); for the judge, which the app has no failure code for, it stops the eval too. Any other
error fails the case as the app ends it (`agent_failed`, `explainer_failed`, `drafter_failed`),
except a replay asking what the recording didn't (`CassetteMissError`). A case that doesn't match
the seeded case file or the corpus raises `SetMismatchError`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Final
from uuid import UUID

import structlog
from pydantic import BaseModel

from raindeer.agents.chat import ChatEvents, ChatModels, ChatTurn, run_turn
from raindeer.agents.claims import SLOT_READERS, CheckedClaim, RunEvidence, resolve_slot
from raindeer.agents.drafter import Drafted, draft_text
from raindeer.agents.explainer import Explained, ExplainerModels, explain
from raindeer.agents.handles import Handles
from raindeer.agents.tools import (
    CORPUS_TOOLS,
    READ_TOOLS,
    DecisionArguments,
    DocumentArguments,
    NoArguments,
    SectionArguments,
    Tool,
    ToolContext,
    ToolOutput,
)
from raindeer.agents.verifier import Verdict, judge, load_slot_sources
from raindeer.commands._explanations import explained_as_of
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import DecisionRepository, DraftRepository
from raindeer.domain.chat import (
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.claims import (
    Claim,
    ClaimPart,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ValueSlot,
)
from raindeer.domain.ids import new_id
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DraftTextFailure, ExplanationFailure
from raindeer.evals.agents.refs import corpus_language
from raindeer.evals.agents.runs import AgentRun, Asking, Drafting, Explaining, Judging
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import (
    BUDGET_EXCEEDED,
    EgressRefusedError,
    ModelRequestError,
    ModelUnavailableError,
)
from raindeer.llm.replay import CassetteMissError
from raindeer.queries._view import open_view
from raindeer.worker.drafts import _record as record_draft_text
from raindeer.worker.explanations import _record as record_explanation

logger = structlog.get_logger(__name__)

type ClientFor = Callable[[str], LlmClient]

# The judge's tool calls read as this agent; no command is called.
JUDGE_AGENT: Final = "eval-judge"
# A legal claim belongs to no case file: its tool context's user is a placeholder no tool reads.
NO_USER: Final = UUID(int=0)
# The chat errors that stop the eval instead of failing a turn.
_STOPPING: Final = {ChatErrorCode.BUDGET_EXCEEDED, ChatErrorCode.MODEL_UNAVAILABLE}
# What the explanation and draft jobs record for a refused request (`worker/`).
MODELS_UNAVAILABLE: Final = "models_unavailable"
_TOOLS: Final[dict[str, Tool[Any]]] = {tool.name: tool for tool in (*READ_TOOLS, *CORPUS_TOOLS)}

type _ModelError = ModelRequestError | ModelUnavailableError | EgressRefusedError


class SetMismatchError(LookupError):
    """A case names something the seeded case file or the corpus doesn't hold as prepared."""


class ModelsStoppedError(Exception):
    """The gateway's budget is spent or a model is unavailable: the eval stops."""

    def __init__(self, key: str, reason: str) -> None:
        super().__init__(f"{key}: {reason}")
        self.key = key
        self.reason = reason


@dataclass(frozen=True)
class WiredAgents:
    client_for: ClientFor

    async def answer(self, services: CommandServices, asking: Asking) -> AgentRun:
        key = f"answer/{asking.id}"
        idle = RunEvidence(as_of=asking.today, language=corpus_language(asking.language))
        body: dict[str, Any] = {"message": asking.question, "locale": asking.language.value}
        if asking.context is not None:
            body["context"] = {"type": asking.context.type.value, "id": str(asking.context.id)}
        correlation_id = new_id()
        posted = await _as_user(services, asking.user_id, "post_chat_message", body, correlation_id)
        turn = ChatTurn(
            user_id=asking.user_id,
            question_id=posted.objects[0].id,
            message_id=new_id(),
            correlation_id=correlation_id,
            locale=asking.language,
            today=asking.today,
        )
        async with self.client_for(key) as llm:
            models = ChatModels(llm=llm, embedder=llm, reranker=llm)
            try:
                recorded = await run_turn(services, models, turn, _UNHEARD)
            except CassetteMissError:
                raise
            except Exception as error:
                # `run_turn` stored the turn as `agent_failed`, as the chat route ends it.
                return _unexpected(key, error, idle, ChatErrorCode.AGENT_FAILED.value)
        outcome = recorded.outcome
        if isinstance(outcome, ChatFailure):
            if outcome.error in _STOPPING:
                raise ModelsStoppedError(key, outcome.error.value)
            return AgentRun(evidence=idle, failure=outcome.error.value)
        if outcome.kind is ChatAnswerKind.REFERRAL:
            return AgentRun(evidence=idle, referral=outcome.referral)
        in_view = asking.context
        return AgentRun(
            evidence=recorded.evidence or idle,
            claims=outcome.claims,
            removed_claims=outcome.removed_claims,
            subject=in_view.id if in_view and in_view.type is ObjectType.DECISION else None,
        )

    async def explain(self, services: CommandServices, explaining: Explaining) -> AgentRun:
        """Requested by the user, explained and recorded as the explanation job does."""
        key = f"explain/{explaining.name}"
        failed = ExplanationFailure.EXPLAINER_FAILED.value
        decision = await _decision(services, explaining.user_id, explaining.decision_id)
        idle = RunEvidence(as_of=_cited_on(decision), language=corpus_language(explaining.locale))
        requested = await _as_user(
            services,
            explaining.user_id,
            "request_explanation",
            {"decision_id": str(decision.id), "locale": explaining.locale.value},
        )
        explanation_id = requested.objects[0].id
        correlation_id = new_id()
        async with self.client_for(key) as llm:
            try:
                outcome = await explain(
                    services,
                    ExplainerModels(llm=llm, embedder=llm, reranker=llm),
                    decision=decision,
                    locale=explaining.locale,
                    as_of=idle.as_of,
                    user_id=explaining.user_id,
                    explanation_id=explanation_id,
                    correlation_id=correlation_id,
                )
            except (ModelRequestError, ModelUnavailableError, EgressRefusedError) as error:
                return _failed(key, error, idle, decision.id)
            except CassetteMissError:
                raise
            except Exception as error:
                return _unexpected(key, error, idle, failed, decision.id)
        try:
            # What the app stores: a run the command refuses shows nothing.
            await record_explanation(
                services, explanation_id, explaining.user_id, correlation_id, outcome
            )
        except Exception as error:
            return _unexpected(key, error, idle, failed, decision.id)
        if not isinstance(outcome, Explained):
            return AgentRun(evidence=idle, failure=outcome.reason.value, subject=decision.id)
        return AgentRun(
            evidence=outcome.evidence,
            claims=tuple(outcome.content.claims()),
            removed_claims=sum(not o.kept for o in outcome.outcomes),
            subject=decision.id,
        )

    async def draft(self, services: CommandServices, drafting: Drafting) -> AgentRun:
        """Started and asked for by the user, drafted and recorded as the drafter job does."""
        key = f"draft/{drafting.name}"
        case = drafting.case
        failed = DraftTextFailure.DRAFTER_FAILED.value
        decision = await _decision(services, drafting.user_id, drafting.decision_id)
        draft = await _started_draft(services, drafting)
        idle = RunEvidence(as_of=_cited_on(decision), language=corpus_language(draft.language))
        correlation_id = new_id()
        async with self.client_for(key) as llm:
            try:
                outcome = await draft_text(
                    services,
                    ExplainerModels(llm=llm, embedder=llm, reranker=llm),
                    draft=draft,
                    spec=case.spec,
                    decision=decision,
                    user_id=drafting.user_id,
                    correlation_id=correlation_id,
                )
            except (ModelRequestError, ModelUnavailableError, EgressRefusedError) as error:
                return _failed(key, error, idle, decision.id)
            except CassetteMissError:
                raise
            except Exception as error:
                return _unexpected(key, error, idle, failed, decision.id)
        try:
            # What the app stores: a run the command refuses shows nothing.
            await record_draft_text(services, draft.id, drafting.user_id, correlation_id, outcome)
        except Exception as error:
            return _unexpected(key, error, idle, failed, decision.id)
        if not isinstance(outcome, Drafted):
            return AgentRun(evidence=idle, failure=outcome.reason.value, subject=decision.id)
        # In the spec's field order, as the drafter keeps them.
        claims = tuple(claim for field in outcome.fields.values() for claim in field.claims)
        return AgentRun(
            evidence=outcome.evidence,
            claims=claims,
            removed_claims=sum(not o.kept for o in outcome.outcomes),
            subject=decision.id,
        )

    async def judge(self, services: CommandServices, judging: Judging) -> Verdict | None:
        key = f"judge/{judging.claim.id}"
        async with self.client_for(key) as llm:
            ctx = _judge_context(services, judging, llm)
            evidence = RunEvidence(as_of=ctx.as_of, language=ctx.language)
            if judging.user_id is None:
                checked = await _legal_claim(ctx, judging, evidence)
            else:
                checked = await _case_claim(ctx, judging, judging.user_id, evidence)
            try:
                found = await judge(llm, checked, evidence, correlation_id=str(ctx.correlation_id))
            except (ModelRequestError, ModelUnavailableError, EgressRefusedError) as error:
                # The app has no failure code for a judge call: any refusal stops the eval.
                reason = _reason(error)
                if reason == MODELS_UNAVAILABLE:
                    reason = type(error).__name__
                raise ModelsStoppedError(key, reason) from error
        return None if found is None else found.verdict


# --- the cases -----------------------------------------------------------------------------------


async def _quiet_status(status: ChatStatus) -> None:
    return None


async def _quiet_tool(call: ChatToolCall) -> None:
    return None


# The stream's events: no one listens in the eval.
_UNHEARD: Final = ChatEvents(status=_quiet_status, tool=_quiet_tool)


async def _as_user(
    services: CommandServices,
    user_id: UUID,
    command: str,
    input: dict[str, Any],
    correlation_id: UUID | None = None,
) -> Any:
    return await dispatch(
        services,
        command,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=correlation_id,
    )


async def _decision(services: CommandServices, user_id: UUID, decision_id: UUID) -> Decision:
    async with open_view(services, user_id) as view:
        found = await view.repo(DecisionRepository).get(decision_id)
    if found is None:
        raise SetMismatchError(f"no seeded decision {decision_id}")
    return found


def _cited_on(decision: Decision) -> date:
    """The day the explanation and draft jobs cite a decision's sections on."""
    as_of = explained_as_of(decision)
    if as_of is None:
        raise SetMismatchError(f"decision {decision.id} has no date to cite its sections on")
    return as_of


async def _started_draft(services: CommandServices, drafting: Drafting) -> Draft:
    """The case's draft as the user starts it: from its decision, in its language, with its
    choices, as `record-draft` does (task 7.14)."""
    case = drafting.case
    source = {"type": "decision", "id": str(drafting.decision_id)}
    created = await _as_user(
        services,
        drafting.user_id,
        "create_draft",
        {"type": case.spec.type.value, "source_object": source, "language": case.golden.language},
    )
    draft_id = created.objects[0].id
    if case.golden.choices:
        fields = {"draft_id": str(draft_id), "fields": dict(case.golden.choices)}
        await _as_user(services, drafting.user_id, "update_draft_fields", fields)
    await _as_user(services, drafting.user_id, "generate_draft_text", {"draft_id": str(draft_id)})
    async with open_view(services, drafting.user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_id)
    if draft is None:
        raise SetMismatchError(f"no draft {draft_id} after starting it")
    return draft


def _unexpected(
    key: str, error: Exception, idle: RunEvidence, failure: str, subject: UUID | None = None
) -> AgentRun:
    """Any other error fails the case with the code the app records for it (the job's last
    attempt, the chat route's turn); its type is logged, never its message."""
    logger.warning("eval_agents.case_failed", key=key, error=type(error).__name__, failure=failure)
    return AgentRun(evidence=idle, failure=failure, subject=subject)


def _failed(key: str, error: _ModelError, idle: RunEvidence, subject: UUID) -> AgentRun:
    """A refused request fails the case as the job records it; a spent budget or an unavailable
    model stops the eval."""
    reason = _reason(error)
    if reason != MODELS_UNAVAILABLE:
        raise ModelsStoppedError(key, reason) from error
    return AgentRun(evidence=idle, failure=MODELS_UNAVAILABLE, subject=subject)


def _reason(error: _ModelError) -> str:
    if isinstance(error, ModelUnavailableError):
        return ChatErrorCode.MODEL_UNAVAILABLE.value
    if isinstance(error, ModelRequestError) and error.reason == BUDGET_EXCEEDED:
        return BUDGET_EXCEEDED
    return MODELS_UNAVAILABLE


# --- the judge's claims --------------------------------------------------------------------------


def _judge_context(services: CommandServices, judging: Judging, llm: LlmClient) -> ToolContext:
    claim = judging.claim
    return ToolContext(
        services=services,
        embedder=llm,
        reranker=llm,
        agent=JUDGE_AGENT,
        user_id=NO_USER if judging.user_id is None else judging.user_id,
        turn_id=new_id(),
        correlation_id=new_id(),
        as_of=claim.as_of,
        language=corpus_language(claim.language),
        handles=Handles(),
    )


async def _read(ctx: ToolContext, name: str, arguments: BaseModel) -> ToolOutput:
    output: ToolOutput = await _TOOLS[name].run(ctx, arguments)
    if output.error is not None:
        raise SetMismatchError(f"{name}: {output.error}")
    return output


async def _legal_claim(ctx: ToolContext, judging: Judging, evidence: RunEvidence) -> CheckedClaim:
    """The claim citing each of its sections as `get_section` serves it on the claim's day."""
    claim = judging.claim
    for cite, prepared in zip(claim.sections, judging.sections, strict=True):
        args = SectionArguments(statute_id=cite.statute, section=cite.section)
        output = await _read(ctx, "get_section", args)
        served = [p.section_version_id for p in output.passages]
        if served != [prepared]:
            raise SetMismatchError(f"{claim.id}: {cite.statute} § {cite.section} served otherwise")
        evidence.add(output)
    citations = tuple(SectionCitation(section_version_id=id) for id in judging.sections)
    return CheckedClaim(Claim(kind=claim.kind, parts=claim.parts, citations=citations), ())


async def _case_claim(
    ctx: ToolContext, judging: Judging, user_id: UUID, evidence: RunEvidence
) -> CheckedClaim:
    """The claim citing its objects as the read tools return them, each slot reading the claim's
    decision or deadline (a case claim names at most one of each)."""
    for ref in judging.objects:
        evidence.add(await _read_object(ctx, ref))
    decision = _first(judging.objects, ObjectType.DECISION)
    deadline = _first(judging.objects, ObjectType.DEADLINE)
    parts: list[ClaimPart] = []
    for part in judging.claim.parts:
        if isinstance(part, ValueSlot):
            reads = SLOT_READERS[part.slot].source
            part = ValueSlot(
                slot=part.slot, ref=decision if reads is ObjectType.DECISION else deadline
            )
        parts.append(part)
    sources = await load_slot_sources(ctx.services, user_id, evidence, subject=decision)
    slots: list[ResolvedSlot] = []
    for part in parts:
        if isinstance(part, ValueSlot):
            resolved = resolve_slot(part, sources)
            if resolved is None:
                raise SetMismatchError(f"{judging.claim.id}: {part.slot} doesn't resolve")
            slots.append(resolved)
    citations = tuple(ObjectCitation(object=ref) for ref in judging.objects)
    claim = Claim(kind=judging.claim.kind, parts=tuple(parts), citations=citations)
    return CheckedClaim(claim, tuple(slots))


async def _read_object(ctx: ToolContext, ref: ObjectRef) -> ToolOutput:
    match ref.type:
        case ObjectType.DECISION:
            return await _read(ctx, "get_decision", DecisionArguments(decision_id=ref.id))
        case ObjectType.DEADLINE:
            return await _read(ctx, "list_deadlines", NoArguments())
        case ObjectType.DOCUMENT:
            return await _read(ctx, "get_document", DocumentArguments(document_id=ref.id))
        case _:
            raise SetMismatchError(f"a labelled claim cites no {ref.type.value}")


def _first(refs: tuple[ObjectRef, ...], type: ObjectType) -> UUID | None:
    return next((ref.id for ref in refs if ref.type is type), None)
