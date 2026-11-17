"""The What if assistant: a change described in the person's own words, answered with the scenario
engine's amounts and, where no engine covers an amount, AI estimates (ADR-0033, task 11.6).

A turn, after `post_chat_message` stored the question in a What if thread:
1. The scope check (`what_if_route` on the small alias) reads the question and the thread's
   earlier questions. Out of scope, the answer is the referral alone.
2. The code loads the case file's facts and benefits through the read tools, so the model starts
   from them and a claim or an estimate may cite them.
3. The tool loop (`what_if_answer` on the scenario alias): `list_facts`, `list_benefits`, the
   corpus tools and the scenario tools, ten steps, no command tool.
4. One structured call over the same conversation writes that answer as claims (`WhatIfClaim`)
   and estimates (`ModelEstimate`).
5. Each estimate is checked in code (`check_estimate`) and judged three times
   (`verify_estimate`); a kept one joins the run's evidence as `estimate-N`, its place.
6. Each claim is checked in code (`check_what_if_claim`) and judged by `verify_claim`: a
   calculation claim against the simulation's output or the estimate it cites. A claim on a
   dropped estimate fails its check and goes with it.
7. The answer holds the kept claims, the kept estimates and the simulations they read (at most
   two); a dropped estimate counts among the statements left out (ADR-0033).
The outcome is recorded as a chat turn's (`agents.chat.record_turn`): the same failure codes and
stream parts. Nothing but the chat message is written: the scenario tools store nothing.
"""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any, Final
from uuid import UUID, uuid5

import structlog
from pydantic import BaseModel, ConfigDict, Field, JsonValue

# Deliberately coupled to the chat agent: one turn shape and its recording, and chat.py's
# helpers used as they are, so the chat agent's code and requests stay unchanged (R1).
from raindeer.agents.chat import (
    Answered,
    ChatEvents,
    ChatModels,
    ChatTurn,
    ContextGoneError,
    ModelRoute,
    _cards,
    _history_messages,
    _Question,
    _shown,
    _thread,
    _tool_call,
    record_turn,
)
from raindeer.agents.claims import (
    CheckedClaim,
    ClaimRefusal,
    RunEvidence,
    WhatIfClaim,
    check_what_if_claim,
)
from raindeer.agents.estimates import (
    EstimateRefusal,
    EstimateVerification,
    ModelEstimate,
    PersonMessage,
    check_estimate,
    load_estimate_sources,
    verify_estimate,
)
from raindeer.agents.explainer import LANGUAGE_NAMES, corpus_language
from raindeer.agents.handles import Handles, estimate_cite
from raindeer.agents.runtime import AgentRun, ToolCallRecord, run_agent
from raindeer.agents.tools import (
    CORPUS_TOOLS,
    READ_TOOLS,
    SCENARIO_TOOLS,
    NoArguments,
    Tool,
    ToolContext,
    ToolText,
    redacted,
)
from raindeer.agents.verifier import (
    CONCURRENCY,
    ClaimOutcome,
    Judgement,
    claim_text,
    judge,
    load_slot_sources,
    verify_prompt,
)
from raindeer.commands._framework import CommandServices
from raindeer.domain.chat import (
    MAX_ANSWER_CLAIMS,
    MAX_ANSWER_ESTIMATES,
    MAX_ANSWER_SIMULATIONS,
    ChatAnswerContent,
    ChatAnswerKind,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.claims import CalculationCitation, CalculationResult, ClaimKind
from raindeer.domain.estimates import Estimate, Simulation
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage
from raindeer.domain.scenarios import SCENARIO_MONTHS, add_months
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load

logger = structlog.get_logger(__name__)

ROUTE_PROMPT: Final = ("what_if_route", "v2")
ANSWER_PROMPT: Final = ("what_if_answer", "v5")
STEP_LIMIT: Final = 10
# The system actor that records What if turns, and the runs' agent name (tracing).
WHAT_IF_AGENT: Final = "what_if"
# The read tools the assistant has, loaded before the loop too: the case file it computes on.
CASE_TOOLS: Final = ("list_facts", "list_benefits")
WHAT_IF_TOOLS: Final[tuple[Tool[Any], ...]] = (
    *(tool for tool in READ_TOOLS if tool.name in CASE_TOOLS),
    *CORPUS_TOOLS,
    *SCENARIO_TOOLS,
)
_TOOLS: Final[dict[str, Tool[Any]]] = {tool.name: tool for tool in WHAT_IF_TOOLS}


class ModelWhatIfAnswer(BaseModel):
    """The What if assistant's answer: claims, and estimates the calculation claims may cite."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claims: list[WhatIfClaim] = Field(min_length=1, max_length=MAX_ANSWER_CLAIMS)
    estimates: list[ModelEstimate] = Field(max_length=MAX_ANSWER_ESTIMATES)


@dataclass(frozen=True)
class EstimateOutcome:
    """What became of one written estimate: refused by a code check, or judged three times."""

    refusal: EstimateRefusal | None = None
    verification: EstimateVerification | None = None

    @property
    def kept(self) -> bool:
        return self.verification is not None and self.verification.kept


@dataclass(frozen=True)
class WhatIfAnswered(Answered):
    # One per written estimate, in order (tracing and the eval).
    estimate_outcomes: tuple[EstimateOutcome, ...] = ()


@dataclass(frozen=True)
class RecordedWhatIfTurn:
    # As judged, before its section citations were stored: views read the stored message.
    outcome: ChatAnswerContent | ChatFailure
    tool_calls: tuple[ChatToolCall, ...]
    claim_outcomes: tuple[ClaimOutcome, ...] = ()
    estimate_outcomes: tuple[EstimateOutcome, ...] = ()
    evidence: RunEvidence | None = None


@cache
def route_prompt() -> Prompt:
    return load(*ROUTE_PROMPT)


@cache
def answer_prompt() -> Prompt:
    return load(*ANSWER_PROMPT)


# --- the turn ------------------------------------------------------------------------------------


async def run_turn(
    services: CommandServices, models: ChatModels, turn: ChatTurn, events: ChatEvents
) -> RecordedWhatIfTurn:
    """Answer the question and record the outcome, as a chat turn is recorded."""

    async def answer(heard: ChatEvents) -> WhatIfAnswered:
        return await answer_question(services, models, turn, heard)

    recorded = await record_turn(services, turn, events, answer, actor=WHAT_IF_AGENT)
    answered = recorded.answered
    if answered is None:
        return RecordedWhatIfTurn(recorded.outcome, recorded.tool_calls)
    return RecordedWhatIfTurn(
        answered.content,
        recorded.tool_calls,
        answered.outcomes,
        answered.estimate_outcomes,
        answered.evidence,
    )


async def answer_question(
    services: CommandServices, models: ChatModels, turn: ChatTurn, events: ChatEvents
) -> WhatIfAnswered:
    """Raises ContextGoneError, AgentRunError, StructuredOutputError and the model errors."""
    await events.status(ChatStatus.THINKING)
    question, history = await _thread(services, turn)
    referral = await _route(models.llm, turn, question, history)
    if referral is not None:
        content = ChatAnswerContent(
            kind=ChatAnswerKind.REFERRAL, referral=referral, as_of=turn.today
        )
        return WhatIfAnswered(content, None)

    await events.status(ChatStatus.SEARCHING)
    ctx = ToolContext(
        services=services,
        embedder=models.embedder,
        reranker=models.reranker,
        agent=WHAT_IF_AGENT,
        user_id=turn.user_id,
        turn_id=turn.question_id,
        correlation_id=turn.correlation_id,
        as_of=turn.today,
        language=corpus_language(turn.locale),
        handles=Handles(),
    )
    loaded = [await _TOOLS[name].run(ctx, NoArguments()) for name in CASE_TOOLS]
    if any(output.error is not None for output in loaded):
        raise ContextGoneError("the case file is gone")
    prompt = answer_prompt()
    first = turn.today.replace(day=1)
    system, instruction = prompt.render(
        today=turn.today.isoformat(),
        first_month=first.isoformat(),
        last_month=add_months(first, SCENARIO_MONTHS - 1).isoformat(),
        language=LANGUAGE_NAMES[turn.locale],
    )
    instructed = Message("user", await redacted(str(instruction.content)))
    messages = [
        system,
        instructed,
        *(Message("user", output.text) for output in loaded),
        *await _history_messages(history),
        Message("user", await redacted(question.content_text)),
    ]

    async def on_call(record: ToolCallRecord) -> None:
        await events.tool(_tool_call(record))

    run = AgentRun(
        alias=prompt.alias,
        prompt=prompt.context(),
        tools=WHAT_IF_TOOLS,
        context=ctx,
        step_limit=STEP_LIMIT,
        temperature=prompt.temperature,
        # The model looped on calls it had made (task 11.10a): one repeat ends the tool calls.
        stop_on_repeat=True,
    )
    result = await run_agent(models.llm, run, messages, on_tool_call=on_call)
    evidence = result.evidence
    for output in loaded:
        evidence.add(output)

    written = await models.llm.structured(
        prompt.alias,
        [*result.conversation, Message("assistant", await redacted(result.text)), instructed],
        ModelWhatIfAnswer,
        prompt.context(str(turn.correlation_id)),
        temperature=prompt.temperature,
    )
    await events.status(ChatStatus.CHECKING)
    correlation_id = str(turn.correlation_id)
    asked = _person_messages(turn, question, history)
    estimate_outcomes = await _check_estimates(
        services, models.llm, turn, written.output.estimates, evidence, ctx.handles, asked
    )
    claims = written.output.claims
    sources = await load_slot_sources(services, turn.user_id, evidence)
    checked = [check_what_if_claim(c, evidence, ctx.handles, sources) for c in claims]
    outcomes = await _judge_claims(models.llm, checked, evidence, correlation_id)
    kept = [
        claim
        for claim, outcome in zip(checked, outcomes, strict=True)
        if outcome.kept and isinstance(claim, CheckedClaim)
    ]
    shown_claims, simulations, estimates = _fit(kept, evidence)
    logger.info(
        "what_if.verified",
        correlation_id=correlation_id,
        steps=result.steps,
        tool_calls=len(result.tool_calls),
        written=len(claims),
        kept=len(shown_claims),
        estimates_written=len(written.output.estimates),
        estimates_kept=len(estimates),
    )
    removed = len(claims) - len(shown_claims) + len(written.output.estimates) - len(estimates)
    content = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=tuple(_shown(claim) for claim in shown_claims),
        removed_claims=removed,
        objects=_cards(shown_claims, result.tool_calls, None),
        as_of=turn.today,
        simulations=simulations,
        estimates=estimates,
    )
    # The judge's alias names the stored citations' verifier: only when a claim was kept.
    alias = verify_prompt().alias if shown_claims else None
    return WhatIfAnswered(content, alias, tuple(outcomes), evidence, estimate_outcomes)


async def _route(
    llm: LlmClient, turn: ChatTurn, question: _Question, history: Sequence[ChatMessage]
) -> str | None:
    """The referral code for an out-of-scope question; None in scope."""
    prompt = route_prompt()
    system, instruction = prompt.render()
    earlier = [
        Message("user", await redacted(f"Earlier question: {m.content}"))
        for m in history
        if m.role is ChatRole.USER and isinstance(m.content, str)
    ]
    messages = [
        system,
        instruction,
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


def _person_messages(
    turn: ChatTurn, question: _Question, history: Sequence[ChatMessage]
) -> list[PersonMessage]:
    """The person's messages in the thread, oldest first, the question last: what an estimate's
    `message` input may quote."""
    earlier = [
        PersonMessage(id=m.id, text=m.content)
        for m in history
        if m.role is ChatRole.USER and isinstance(m.content, str)
    ]
    return [*earlier, PersonMessage(id=turn.question_id, text=question.content_text)]


# --- estimates and claims ------------------------------------------------------------------------


def estimate_id(question_id: UUID, position: int) -> UUID:
    """The id of the answer's estimate at `position` (from 1): the same when the turn is run
    again on the same question."""
    return uuid5(question_id, estimate_cite(position))


async def _check_estimates(
    services: CommandServices,
    llm: LlmClient,
    turn: ChatTurn,
    written: Sequence[ModelEstimate],
    evidence: RunEvidence,
    handles: Handles,
    asked: Sequence[PersonMessage],
) -> tuple[EstimateOutcome, ...]:
    """Check and judge each estimate; a kept one joins `evidence` under `estimate-N`."""
    if not written:
        return ()
    sources = await load_estimate_sources(services, turn.user_id, evidence, asked)
    outcomes: list[EstimateOutcome] = []
    for position, estimate in enumerate(written, start=1):
        checked = check_estimate(
            estimate, evidence, handles, sources, id=estimate_id(turn.question_id, position)
        )
        if isinstance(checked, EstimateRefusal):
            outcomes.append(EstimateOutcome(refusal=checked))
            continue
        verification = await verify_estimate(
            llm, checked, evidence, handles, asked, correlation_id=str(turn.correlation_id)
        )
        outcomes.append(EstimateOutcome(verification=verification))
        if verification.kept:
            evidence.add_estimate(estimate_cite(position), checked)
    return tuple(outcomes)


async def _judge_claims(
    llm: LlmClient,
    checked: Sequence[CheckedClaim | ClaimRefusal],
    evidence: RunEvidence,
    correlation_id: str,
) -> list[ClaimOutcome]:
    """Judge every claim that passed its checks, at most CONCURRENCY at once, as the verifier
    does. Raises the first model error."""
    gate = asyncio.Semaphore(CONCURRENCY)

    async def judged(claim: CheckedClaim) -> Judgement | None:
        async with gate:
            if claim.claim.kind is ClaimKind.CALCULATION:
                return await _judge_calculation(llm, claim, evidence, correlation_id)
            return await judge(llm, claim, evidence, correlation_id=correlation_id)

    try:
        async with asyncio.TaskGroup() as group:
            tasks = {
                index: group.create_task(judged(claim))
                for index, claim in enumerate(checked)
                if isinstance(claim, CheckedClaim)
            }
    except ExceptionGroup as failed:
        raise failed.exceptions[0] from None
    return [
        ClaimOutcome(judgement=tasks[index].result())
        if isinstance(claim, CheckedClaim)
        else ClaimOutcome(refusal=claim)
        for index, claim in enumerate(checked)
    ]


async def _judge_calculation(
    llm: LlmClient, claim: CheckedClaim, evidence: RunEvidence, correlation_id: str
) -> Judgement | None:
    """`verify_claim`'s verdict on a calculation claim, read against each result it cites: a
    simulation's output as the model read it, an estimate as JSON with its working. The layout
    is the verifier's: the instruction, the statement, one message per source."""
    prompt = verify_prompt()
    statement = await redacted(claim_text(claim.claim, claim.slots))
    sources: list[ToolText] = []
    for citation in claim.claim.citations:
        if not isinstance(citation, CalculationCitation):
            continue
        if citation.result is CalculationResult.SIMULATION:
            sources.append(evidence.simulations[citation.result_id].text)
        else:
            ((cite, estimate),) = [
                (c, e) for c, e in evidence.estimates.items() if e.id == citation.result_id
            ]
            sources.append(await estimate_text(cite, estimate))
    messages = [*prompt.render(), Message("user", statement)]
    messages += [Message("user", source) for source in sources]
    try:
        result = await llm.structured(
            prompt.alias,
            messages,
            Judgement,
            prompt.context(correlation_id),
            temperature=prompt.temperature,
        )
    except StructuredOutputError:
        logger.warning("what_if.invalid_judgement", correlation_id=correlation_id)
        return None
    return result.output


async def estimate_text(cite: str, estimate: Estimate) -> ToolText:
    """An estimate as its claims' judge reads it, redacted: its cite, what it estimates, its
    amount, its inputs and working with their labels, and its assumptions. Names, units and
    operations are JSON keys, which redaction never takes for a name.

    The amount is under "value", as the claim's slot `estimate.value` names it: under "amount"
    the judge read the slot's name as not the source's and answered value_mismatch (task Q.3)."""
    inputs: dict[str, JsonValue] = {}
    for item in estimate.inputs:
        given: dict[str, JsonValue] = {item.unit.value: str(item.value), "source": item.source.type}
        if item.label is not None:
            given["label"] = item.label.text
        inputs[item.name] = given
    steps: dict[str, JsonValue] = {}
    for step in estimate.steps:
        shown: dict[str, JsonValue] = {step.operation.value: list(step.operands)}
        if step.places is not None:
            shown["places"] = step.places
        shown["result"] = str(step.result)
        if step.label is not None:
            shown["label"] = step.label.text
        steps[step.name] = shown
    cents = estimate.amount.cents
    sign = "-" if cents < 0 else ""
    data: dict[str, JsonValue] = {
        "estimate": cite,
        "estimate_of": " ".join(run.text for run in estimate.subject),
        "value": {estimate.unit.value: f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"},
        "inputs": inputs,
        "steps": steps,
        "assumptions": [run.text for run in estimate.assumptions],
    }
    return await redacted(json.dumps(data, ensure_ascii=False))


def _fit(
    kept: Sequence[CheckedClaim], evidence: RunEvidence
) -> tuple[list[CheckedClaim], tuple[Simulation, ...], tuple[Estimate, ...]]:
    """The kept claims, simulations and estimates an answer can hold, engine first (ADR-0033):
    the claims in their order, each with the simulations it cites and those its estimates read,
    then the kept estimates no claim brought in, while the simulations fit in
    MAX_ANSWER_SIMULATIONS. One that doesn't fit is left out, a claim with what it cites."""
    estimates = {e.id: e for e in evidence.estimates.values()}
    held: dict[UUID, None] = {}
    shown: set[UUID] = set()

    def fits(needed: set[UUID]) -> bool:
        if len(held.keys() | needed) > MAX_ANSWER_SIMULATIONS:
            return False
        held.update(dict.fromkeys(sorted(needed - held.keys())))
        return True

    claims: list[CheckedClaim] = []
    for claim in kept:
        cited = [c for c in claim.claim.citations if isinstance(c, CalculationCitation)]
        on_estimates = {c.result_id for c in cited if c.result is CalculationResult.ESTIMATE}
        needed = {c.result_id for c in cited if c.result is CalculationResult.SIMULATION}
        for id in on_estimates:
            needed |= estimates[id].simulation_ids()
        if fits(needed):
            claims.append(claim)
            shown |= on_estimates
    for estimate in estimates.values():
        if estimate.id not in shown and fits(estimate.simulation_ids()):
            shown.add(estimate.id)
    simulations = tuple(evidence.simulations[id].simulation for id in held)
    return claims, simulations, tuple(e for e in estimates.values() if e.id in shown)
