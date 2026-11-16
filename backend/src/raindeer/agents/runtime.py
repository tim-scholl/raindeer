"""The agents' tool loop over `LlmClient` (ADR-0023, task 7.6).

Send the messages and the tools; run the tool calls the model made, in order; send their results
back; repeat until the model answers without tool calls. A run fails with `AgentRunError` when:
- the step limit is reached (6 by default, as for chat);
- an answer is cut off at the output limit (`finish_reason` `length`);
- a second call in the run has arguments that don't fit its tool. The first gets one corrective
  tool error, listing error types and places, never values. A list sent as a JSON-encoded
  string is decoded first (`_decoded`, task 7.16b);
- the model answers with neither text nor tool calls.

A run with `stop_on_repeat` (the What if agent's, task 11.10a) doesn't run a call it already ran
with the same arguments: the call gets a fixed note, and the next step offers no tools, so the
model answers with what it has. Without it, every request is as before.

What goes back to the model is typed for the egress guard: tool results as their tools made them
(redacted or public), and the model's own text and tool-call arguments redacted like any text.
The caller builds the first messages the same way (`outbound_text`, `redacted`). One parent
observation covers the run (ADR-0014), with the correlation id; no transaction is open while the
model answers, since every tool opens and closes its own.
"""

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import UnionType
from typing import Any, Union, get_args, get_origin

import structlog
from pydantic import BaseModel, ValidationError

from raindeer.agents.claims import RunEvidence
from raindeer.agents.handles import UnknownHandleError
from raindeer.agents.tools import Tool, ToolContext, ToolOutput, redacted
from raindeer.domain.refs import ObjectRef
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.types import CallContext, Message, ToolCall

logger = structlog.get_logger(__name__)

DEFAULT_STEP_LIMIT = 6

# Sent back once for a call that doesn't fit its tool. Recorded on the run's trace, so a trace
# shows which wording it used; a new wording gets a new version.
_CORRECTION = (
    "The tool call could not be run. Errors: {errors}. "
    "Call a listed tool again with arguments that match its schema."
)
_CORRECTION_VERSION = "t1"
INVALID_ARGUMENTS = "invalid_arguments"
# The note a repeated call gets instead of its result (`stop_on_repeat`); versioned as the
# correction is.
_REPEATED = (
    "This call was already made with the same arguments; its result is above. "
    "Answer the question now with what you have."
)
_REPEATED_VERSION = "r1"
REPEATED_CALL = "repeated_call"
# Stands for a tool name the model made up, wherever the name would go on: the name is model
# output, and only listed names are known to carry nothing else.
UNKNOWN_TOOL = "unknown_tool"


class AgentFailure(StrEnum):
    STEP_LIMIT = "step_limit"
    CUT_OFF = "cut_off"
    INVALID_ARGUMENTS = INVALID_ARGUMENTS
    NO_ANSWER = "no_answer"


class AgentRunError(Exception):
    """A run that ended without an answer. The message holds fixed text only."""

    def __init__(self, agent: str, reason: AgentFailure, *, steps: int) -> None:
        super().__init__(f"agent {agent} failed: {reason.value} after {steps} steps")
        self.agent = agent
        self.reason = reason
        self.steps = steps


@dataclass(frozen=True)
class AgentRun:
    """One run: which agent (`context.agent`), on which alias and prompt, with which tools,
    for whom."""

    alias: Alias
    # The prompt's name and version; the run sets the correlation id from `context`.
    prompt: CallContext
    tools: Sequence[Tool[Any]]
    context: ToolContext
    step_limit: int = DEFAULT_STEP_LIMIT
    temperature: float | None = None
    # The position of the run's first tool call in its turn: a second run under the same turn
    # id starts after the first run's calls, so their idempotency keys and `call-N` ids differ.
    first_position: int = 1
    # Don't run a call the run already ran with the same arguments; offer no tools after one.
    stop_on_repeat: bool = False

    def __post_init__(self) -> None:
        if self.step_limit < 1 or self.first_position < 1:
            raise ValueError("a run needs a step limit and a first position of at least 1")

    @property
    def agent(self) -> str:
        return self.context.agent


@dataclass(frozen=True)
class ToolCallRecord:
    # In the turn, from 1: the chat stream's `call-N` and the idempotency key's position.
    position: int
    name: str
    objects: tuple[ObjectRef, ...]
    error: str | None


@dataclass(frozen=True)
class AgentResult:
    text: str = field(repr=False)
    steps: int
    tool_calls: tuple[ToolCallRecord, ...]
    # What the tools returned, for the claims' checks and the verifier (ADR-0024, task 7.11).
    evidence: RunEvidence
    # The messages sent on the last step, typed for the egress guard: a follow-up call (the chat
    # agent's claims, task 7.13) continues from them. Without the final answer.
    conversation: tuple[Message, ...] = field(default=(), repr=False)


type OnToolCall = Callable[[ToolCallRecord], Awaitable[None]]


class _InvalidCall(Exception):
    def __init__(self, errors: list[dict[str, Any]]) -> None:
        super().__init__("invalid tool call")
        self.errors = errors


async def run_agent(
    llm: LlmClient,
    run: AgentRun,
    messages: Sequence[Message],
    *,
    on_tool_call: OnToolCall | None = None,
) -> AgentResult:
    """Run the loop from `messages` to the model's answer. `on_tool_call` hears of each call
    once it has run (the chat stream's `data-tool` parts).

    Raises AgentRunError; model errors (`ModelUnavailableError`, `ModelRequestError`,
    `EgressRefusedError`) pass through."""
    ctx = replace(run.prompt, correlation_id=str(run.context.correlation_id))
    tools = {tool.name: tool for tool in run.tools}
    specs = [tool.spec for tool in run.tools]
    conversation = list(messages)
    records: list[ToolCallRecord] = []
    evidence = RunEvidence(as_of=run.context.as_of, language=run.context.language)
    attempts = 0
    corrected = False
    ran: set[tuple[str, str]] = set()
    repeated = False
    with llm.tracer.run(
        f"agent.{run.agent}",
        run.alias,
        ctx,
        metadata={
            "agent": run.agent,
            "tools": list(tools),
            "step_limit": run.step_limit,
            **({"repeated_version": _REPEATED_VERSION} if run.stop_on_repeat else {}),
        },
    ) as observation:
        for step in range(1, run.step_limit + 1):
            offered = () if repeated else specs
            result = await llm.chat(
                run.alias, conversation, ctx, tools=offered, temperature=run.temperature
            )
            attempts += result.attempts
            if result.finish_reason == "length":
                raise _failed(run, AgentFailure.CUT_OFF, step)
            if result.tool_calls and step == run.step_limit:
                # Their results could never reach the model: a direct command would change the
                # case file for a turn that fails.
                raise _failed(run, AgentFailure.STEP_LIMIT, step)
            if not result.tool_calls:
                if not result.text:
                    raise _failed(run, AgentFailure.NO_ANSWER, step)
                observation.finish(
                    attempts=attempts,
                    metadata={
                        "steps": step,
                        "tool_calls": len(records),
                        "corrected": corrected,
                        "correction_version": _CORRECTION_VERSION,
                        **({"repeated": repeated} if run.stop_on_repeat else {}),
                    },
                )
                return AgentResult(
                    text=result.text,
                    steps=step,
                    tool_calls=tuple(records),
                    evidence=evidence,
                    conversation=tuple(conversation),
                )
            calls = [_decoded(call, tools) for call in result.tool_calls]
            conversation.append(await _assistant_turn(result.text, calls, tools))
            for call in calls:
                position = run.first_position + len(records)
                key = (call.name, _arguments_key(call))
                try:
                    if run.stop_on_repeat and key in ran:
                        repeated = True
                        output = ToolOutput(text=await redacted(_REPEATED), error=REPEATED_CALL)
                    else:
                        output = await _call(tools, call, replace(run.context, position=position))
                        ran.add(key)
                except _InvalidCall as invalid:
                    if corrected:
                        raise _failed(run, AgentFailure.INVALID_ARGUMENTS, step) from None
                    corrected = True
                    output = await _correction(invalid.errors)
                conversation.append(Message("tool", output.text, tool_call_id=call.id))
                evidence.add(output)
                name = call.name if call.name in tools else UNKNOWN_TOOL
                record = ToolCallRecord(position, name, output.objects, output.error)
                records.append(record)
                if on_tool_call is not None:
                    await on_tool_call(record)
        raise _failed(run, AgentFailure.STEP_LIMIT, run.step_limit)


def _decoded(call: ToolCall, tools: dict[str, Tool[Any]]) -> ToolCall:
    """The call with each list its model sent as a JSON-encoded string decoded, as the explain
    alias sent `statutes` (task 7.16b): its tool gets a list, and the arguments going back hold
    no escaped quotes, across which redaction took a statute id for a name and broke the JSON.
    Only a field whose type takes a list is decoded; a string field keeps list-like text. Any
    other call stays as the model wrote it, byte for byte, so recorded requests keep their
    hashes."""
    tool = tools.get(call.name)
    if tool is None:
        return call
    try:
        raw = json.loads(call.arguments or "{}")
    except ValueError:
        return call
    if not isinstance(raw, dict):
        return call
    fields = tool.arguments.model_fields
    decoded = {
        key: _list_or_value(value)
        if key in fields and _takes_list(fields[key].annotation)
        else value
        for key, value in raw.items()
    }
    if decoded == raw:
        return call
    return replace(call, arguments=json.dumps(decoded, ensure_ascii=False))


def _arguments_key(call: ToolCall) -> str:
    """The call's arguments in one spelling, whatever their order or spacing."""
    try:
        return json.dumps(json.loads(call.arguments or "{}"), sort_keys=True)
    except ValueError:
        return call.arguments


def _takes_list(annotation: object) -> bool:
    """Whether a field's type is a list, or a union with one (`list[X] | None`)."""
    if get_origin(annotation) is list:
        return True
    return get_origin(annotation) in (Union, UnionType) and any(
        _takes_list(member) for member in get_args(annotation)
    )


def _list_or_value(value: object) -> object:
    if not isinstance(value, str):
        return value
    try:
        found = json.loads(value)
    except ValueError:
        return value
    return found if isinstance(found, list) else value


async def _assistant_turn(
    text: str | None, calls: Sequence[ToolCall], tools: dict[str, Tool[Any]]
) -> Message:
    """The model's tool-call turn as it goes back to the model: its text and arguments redacted,
    since the egress guard takes nothing else, and a made-up tool name replaced (ADR-0023
    amendment, task 7.6)."""
    sent = [
        ToolCall(
            id=call.id,
            name=call.name if call.name in tools else UNKNOWN_TOOL,
            arguments=await redacted(call.arguments),
        )
        for call in calls
    ]
    said = await redacted(text) if text else ""
    return Message("assistant", said, tool_calls=tuple(sent))


async def _call(tools: dict[str, Tool[Any]], call: ToolCall, ctx: ToolContext) -> ToolOutput:
    """Validate the call's arguments, handles mapped back to ids, and run its tool.

    Raises _InvalidCall for an unknown tool, arguments that aren't a JSON object, an unknown
    handle or a validation error."""
    tool = tools.get(call.name)
    if tool is None:
        raise _InvalidCall([{"type": "unknown_tool", "loc": ["name"]}])
    try:
        raw = json.loads(call.arguments or "{}")
    except ValueError:
        raise _InvalidCall([{"type": "json_invalid", "loc": []}]) from None
    if not isinstance(raw, dict):
        raise _InvalidCall([{"type": "dict_type", "loc": []}])
    try:
        arguments: BaseModel = tool.arguments.model_validate(ctx.handles.resolve_arguments(raw))
    except UnknownHandleError:
        raise _InvalidCall([{"type": "unknown_handle", "loc": []}]) from None
    except ValidationError as error:
        errors = error.errors(include_url=False, include_context=False, include_input=False)
        # Types and places only: a message can quote part of the value.
        raise _InvalidCall([{"type": e["type"], "loc": list(e["loc"])} for e in errors]) from None
    return await tool.run(ctx, arguments)


async def _correction(errors: list[dict[str, Any]]) -> ToolOutput:
    text = _CORRECTION.format(errors=json.dumps(errors, ensure_ascii=False))
    return ToolOutput(text=await redacted(text), error=INVALID_ARGUMENTS)


def _failed(run: AgentRun, reason: AgentFailure, steps: int) -> AgentRunError:
    logger.warning(
        "agent.run_failed",
        agent=run.agent,
        reason=reason.value,
        steps=steps,
        correlation_id=str(run.context.correlation_id),
    )
    return AgentRunError(run.agent, reason, steps=steps)
