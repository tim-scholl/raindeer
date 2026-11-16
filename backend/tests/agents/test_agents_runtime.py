"""The agents' tool loop (ADR-0023, task 7.6) against a scripted model and fake tools: steps,
the one corrective tool error, the step limit, cut-off and empty answers, handles, what goes
back to the model, and the run's trace."""

import json
import uuid
from dataclasses import replace
from typing import Any, Literal

import pytest
from agent_support import (
    AS_OF,
    ScriptedModel,
    agent_run,
    completion,
    make_client,
    tool_call,
    tool_context,
    unused_services,
)
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import BaseModel, ConfigDict, SecretStr
from structlog.testing import capture_logs

from raindeer.agents.runtime import (
    REPEATED_CALL,
    AgentFailure,
    AgentResult,
    AgentRunError,
    ToolCallRecord,
    run_agent,
)
from raindeer.agents.tools import NoArguments, Tool, ToolContext, ToolOutput, case_output, redacted
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.llm.errors import EgressRefusedError
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import Message
from raindeer.security.outbound import outbound_text
from raindeer.security.public import public_text

SENTINEL = "SENTINEL-runtime-7f3c"
EMAIL = "testi.henkilo@example.com"


class Item(BaseModel):
    id: uuid.UUID
    name: str


class Items(BaseModel):
    items: list[Item]


class ItemArguments(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    item_id: uuid.UUID


class EchoArguments(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    word: Literal["yes", "no"]


class PickArguments(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    statutes: list[str] | None = None
    query: str = ""


class Tools:
    """Fake tools that record what they were called with."""

    def __init__(self) -> None:
        self.item_id = new_id()
        self.received: list[object] = []

    async def find(self, ctx: ToolContext, args: NoArguments) -> ToolOutput:
        self.received.append(ctx.position)
        found = Items(items=[Item(id=self.item_id, name="TEST item")])
        return await case_output(ctx, found, [ObjectRef(type=ObjectType.DOCUMENT, id=self.item_id)])

    async def get(self, ctx: ToolContext, args: ItemArguments) -> ToolOutput:
        self.received.append(args.item_id)
        return await case_output(ctx, Item(id=args.item_id, name="TEST item"))

    async def echo(self, ctx: ToolContext, args: EchoArguments) -> ToolOutput:
        self.received.append(args.word)
        return ToolOutput(text=await redacted(args.word))

    def all(self) -> list[Tool[Any]]:
        return [
            Tool("find_items", "Find the items.", NoArguments, self.find),
            Tool("get_item", "One item.", ItemArguments, self.get),
            Tool("echo", "Say yes or no.", EchoArguments, self.echo),
        ]


class PickTools(Tools):
    """The fake tools and one taking a list."""

    async def pick(self, ctx: ToolContext, args: PickArguments) -> ToolOutput:
        self.received.append(args.statutes if args.statutes is not None else args.query)
        return ToolOutput(text=await redacted("TEST picked"))

    def all(self) -> list[Tool[Any]]:
        return [*super().all(), Tool("pick", "Pick statutes.", PickArguments, self.pick)]


async def _first_messages() -> list[Message]:
    # As an agent builds them: prompt text public, the user's words redacted, joined (ADR-0023).
    question = await redacted(f"TEST mikä on {EMAIL}?")
    return [
        Message("system", public_text("TEST instructions")),
        Message("user", outbound_text(public_text("TEST question: "), question)),
    ]


async def _run(
    model: ScriptedModel,
    tools: Tools,
    *,
    step_limit: int = 6,
    tracer: ModelTracer | None = None,
    stop_on_repeat: bool = False,
) -> tuple[AgentResult, list[ToolCallRecord]]:
    heard: list[ToolCallRecord] = []

    async def hear(record: ToolCallRecord) -> None:
        heard.append(record)

    run = agent_run(tools.all(), tool_context(unused_services()), step_limit=step_limit)
    run = replace(run, stop_on_repeat=stop_on_repeat)
    async with make_client(model, tracer) as client:
        result = await run_agent(client, run, await _first_messages(), on_tool_call=hear)
    return result, heard


async def test_a_two_step_run_answers_after_its_tool_calls() -> None:
    tools = Tools()
    model = ScriptedModel(
        [
            completion(calls=[tool_call("find_items", {}, "call_x")]),
            completion(calls=[tool_call("get_item", {"item_id": "ref-1"}, "call_y")]),
            completion("TEST answer"),
        ]
    )
    result, heard = await _run(model, tools)

    assert result.text == "TEST answer"
    assert result.steps == 3
    item = ObjectRef(type=ObjectType.DOCUMENT, id=tools.item_id)
    expected = (
        ToolCallRecord(position=1, name="find_items", objects=(item,), error=None),
        ToolCallRecord(position=2, name="get_item", objects=(), error=None),
    )
    assert result.tool_calls == expected
    assert tuple(heard) == expected
    # The evidence keeps what each object was returned in, as the model read it (task 7.11).
    assert list(result.evidence.objects) == [item]
    assert tools.item_id not in result.evidence.passages
    (output,) = result.evidence.objects[item]
    assert '"ref-1"' in output
    assert result.evidence.as_of == AS_OF
    # The tool got the id; the model only ever saw its handle.
    assert tools.received == [1, tools.item_id]
    assert str(tools.item_id) not in str(model.bodies)
    second = model.messages(1)
    assert second[2]["role"] == "assistant"
    assert second[2]["tool_calls"][0]["function"]["name"] == "find_items"
    assert second[3]["role"] == "tool"
    assert second[3]["tool_call_id"] == "call_x"
    assert '"ref-1"' in second[3]["content"]
    assert len(model.bodies) == 3
    assert [t["function"]["name"] for t in model.bodies[0]["tools"]] == [
        "find_items",
        "get_item",
        "echo",
    ]


async def test_several_calls_in_one_step_run_in_order() -> None:
    tools = Tools()
    model = ScriptedModel(
        [
            completion(
                calls=[
                    tool_call("echo", {"word": "yes"}, "call_1"),
                    tool_call("echo", {"word": "no"}, "call_2"),
                ]
            ),
            completion("TEST answer"),
        ]
    )
    result, _ = await _run(model, tools)

    assert tools.received == ["yes", "no"]
    assert [r.position for r in result.tool_calls] == [1, 2]
    replies = [m for m in model.messages(1) if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in replies] == ["call_1", "call_2"]


@pytest.mark.parametrize(
    ("call", "error_type"),
    [
        (tool_call("echo", {"word": SENTINEL}), "literal_error"),
        (tool_call("echo", {"word": "yes", "extra": SENTINEL}), "extra_forbidden"),
        (tool_call("echo", f"{{not json {SENTINEL}"), "json_invalid"),
        (tool_call("echo", '["yes"]'), "dict_type"),
        (tool_call("get_item", {"item_id": "ref-9"}), "unknown_handle"),
        (tool_call("get_item", {"item_id": str(uuid.uuid4())}), "unknown_handle"),
        (tool_call(f"no_such_tool_{SENTINEL}", {}), "unknown_tool"),
    ],
    ids=["literal", "extra", "not-json", "not-object", "unknown-handle", "raw-id", "unknown-tool"],
)
async def test_an_invalid_call_gets_one_corrective_error(
    call: dict[str, object], error_type: str
) -> None:
    tools = Tools()
    model = ScriptedModel(
        [
            completion(calls=[call]),
            completion(calls=[tool_call("echo", {"word": "yes"}, "call_b")]),
            completion("TEST answer"),
        ]
    )
    result, _ = await _run(model, tools)

    assert result.text == "TEST answer"
    first, second = result.tool_calls
    assert first.error == "invalid_arguments"
    assert second.error is None
    assert tools.received == ["yes"]
    (correction,) = [m for m in model.messages(1) if m["role"] == "tool"]
    assert error_type in correction["content"]
    # Error types and places only: none of the model's values come back in the correction.
    assert SENTINEL not in correction["content"]


async def test_a_made_up_tool_name_is_recorded_as_unknown() -> None:
    model = ScriptedModel(
        [completion(calls=[tool_call(f"no_such_tool_{SENTINEL}", {})]), completion("TEST answer")]
    )
    result, heard = await _run(model, Tools())

    assert [r.name for r in result.tool_calls] == ["unknown_tool"]
    assert heard[0].name == "unknown_tool"
    assert model.messages(1)[2]["tool_calls"][0]["function"]["name"] == "unknown_tool"
    assert SENTINEL not in str(model.bodies)


async def test_a_later_run_in_the_turn_continues_its_positions() -> None:
    tools = Tools()
    model = ScriptedModel(
        [completion(calls=[tool_call("find_items", {})]), completion("TEST answer")]
    )
    run = replace(agent_run(tools.all(), tool_context(unused_services())), first_position=4)
    async with make_client(model) as client:
        result = await run_agent(client, run, await _first_messages())

    assert [r.position for r in result.tool_calls] == [4]
    assert tools.received == [4]


async def test_a_second_invalid_call_fails_the_run() -> None:
    model = ScriptedModel(
        [
            completion(calls=[tool_call("echo", {"word": "maybe"})]),
            completion(calls=[tool_call("echo", {"word": "perhaps"})]),
        ]
    )
    with pytest.raises(AgentRunError) as raised:
        await _run(model, Tools())

    assert raised.value.reason is AgentFailure.INVALID_ARGUMENTS
    assert raised.value.steps == 2
    assert model.completions == []


async def test_the_step_limit_ends_a_run_that_keeps_calling_tools() -> None:
    tools = Tools()
    model = ScriptedModel(
        [completion(calls=[tool_call("echo", {"word": "yes"}, f"call_{n}")]) for n in range(2)]
    )
    with pytest.raises(AgentRunError) as raised:
        await _run(model, tools, step_limit=2)

    assert raised.value.reason is AgentFailure.STEP_LIMIT
    assert len(model.bodies) == 2
    # The last step's calls aren't run: their results could never reach the model.
    assert tools.received == ["yes"]


async def test_a_repeated_call_is_not_run_and_the_model_answers_without_tools() -> None:
    # Task 11.10a: the What if agent's runs, which looped on calls they had already made.
    tools = Tools()
    model = ScriptedModel(
        [
            completion(calls=[tool_call("echo", {"word": "yes"}, "call_a")]),
            completion(
                calls=[
                    tool_call("echo", {"word": "no"}, "call_b"),
                    tool_call("echo", {"word": "yes"}, "call_c"),
                ]
            ),
            completion("TEST answer"),
        ]
    )

    result, heard = await _run(model, tools, stop_on_repeat=True)

    assert result.text == "TEST answer"
    # The new call ran; the repeated one didn't, and says so in its record.
    assert tools.received == ["yes", "no"]
    assert [r.error for r in heard] == [None, None, REPEATED_CALL]
    third = model.messages(2)
    assert third[-1]["role"] == "tool" and third[-1]["tool_call_id"] == "call_c"
    assert "already" in third[-1]["content"]
    # Tools offered until the repeat, none after it.
    assert ["tools" in body for body in model.bodies] == [True, True, False]


async def test_without_the_guard_a_repeated_call_runs_again() -> None:
    tools = Tools()
    model = ScriptedModel(
        [
            completion(calls=[tool_call("echo", {"word": "yes"}, "call_a")]),
            completion(calls=[tool_call("echo", {"word": "yes"}, "call_b")]),
            completion("TEST answer"),
        ]
    )

    result, heard = await _run(model, tools)

    assert tools.received == ["yes", "yes"]
    assert [r.error for r in heard] == [None, None]
    assert all("tools" in body for body in model.bodies)
    assert result.text == "TEST answer"


async def test_the_same_arguments_in_another_order_are_a_repeat() -> None:
    tools = PickTools()
    model = ScriptedModel(
        [
            completion(calls=[tool_call("pick", {"query": "x", "statutes": None}, "call_a")]),
            completion(calls=[tool_call("pick", {"statutes": None, "query": "x"}, "call_b")]),
            completion("TEST answer"),
        ]
    )

    _, heard = await _run(model, tools, stop_on_repeat=True)

    assert [r.error for r in heard] == [None, REPEATED_CALL]


async def test_an_answer_cut_off_at_the_output_limit_fails_the_step() -> None:
    model = ScriptedModel([completion("TEST half an ans", finish_reason="length")])
    with pytest.raises(AgentRunError) as raised:
        await _run(model, Tools())

    assert raised.value.reason is AgentFailure.CUT_OFF


async def test_tool_calls_cut_off_at_the_output_limit_are_not_run() -> None:
    tools = Tools()
    model = ScriptedModel(
        [completion(calls=[tool_call("echo", {"word": "yes"})], finish_reason="length")]
    )
    with pytest.raises(AgentRunError) as raised:
        await _run(model, tools)

    assert raised.value.reason is AgentFailure.CUT_OFF
    assert tools.received == []


async def test_an_empty_answer_fails_the_run() -> None:
    model = ScriptedModel([completion(None)])
    with pytest.raises(AgentRunError) as raised:
        await _run(model, Tools())

    assert raised.value.reason is AgentFailure.NO_ANSWER


async def test_a_failed_run_logs_its_reason_without_text() -> None:
    model = ScriptedModel([completion(f"TEST {SENTINEL}", finish_reason="length")])
    with capture_logs() as logs, pytest.raises(AgentRunError) as raised:
        await _run(model, Tools())

    (entry,) = [e for e in logs if e["event"] == "agent.run_failed"]
    assert entry["reason"] == "cut_off"
    assert SENTINEL not in str(logs) + str(raised.value)


async def test_what_goes_back_to_the_model_is_redacted() -> None:
    # The model's own text and arguments are redacted like the user's words (ADR-0023
    # amendment), so the hosted alias's egress guard accepts the second step.
    model = ScriptedModel(
        [
            completion(f"TEST kirjoitan {EMAIL}", calls=[tool_call("echo", {"word": "yes"})]),
            completion("TEST answer"),
        ]
    )
    await _run(model, Tools())

    assert EMAIL not in str(model.bodies)
    assistant = model.messages(1)[2]
    assert "[EMAIL]" in assistant["content"]
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"word": "yes"}'
    assert "[EMAIL]" in model.messages(0)[1]["content"]


async def test_a_list_sent_as_a_json_string_is_decoded_before_it_runs_and_goes_back() -> None:
    # Qwen sent `statutes` as a JSON-encoded string; redacting its escaped quotes turned a
    # statute id into [NAME] and broke the JSON the gateway got back (task 7.16b, in-26).
    sent = json.dumps({"statutes": json.dumps(["434/2003", "731/2001"])})
    model = ScriptedModel([completion(calls=[tool_call("pick", sent)]), completion("TEST answer")])
    tools = PickTools()

    result, _ = await _run(model, tools)

    assert result.tool_calls[0].error is None
    assert tools.received == [["434/2003", "731/2001"]]
    echoed = model.messages(1)[2]["tool_calls"][0]["function"]["arguments"]
    assert json.loads(echoed) == {"statutes": ["434/2003", "731/2001"]}


async def test_a_string_field_keeps_list_like_text_as_sent() -> None:
    # Only a field that takes a list is decoded; a query that reads like a list stays a string.
    query = json.dumps(["valitus", "määräaika"])
    sent = json.dumps({"query": query})
    model = ScriptedModel([completion(calls=[tool_call("pick", sent)]), completion("TEST answer")])
    tools = PickTools()

    result, _ = await _run(model, tools)

    assert result.tool_calls[0].error is None
    assert tools.received == [query]
    echoed = model.messages(1)[2]["tool_calls"][0]["function"]["arguments"]
    assert echoed == sent


async def test_plain_first_messages_are_refused_by_the_egress_guard() -> None:
    model = ScriptedModel([completion("TEST answer")])
    run = agent_run(Tools().all(), tool_context(unused_services()))
    async with make_client(model) as client:
        with pytest.raises(EgressRefusedError):
            await run_agent(client, run, [Message("user", f"TEST {EMAIL}")])
    assert model.bodies == []


async def test_one_parent_observation_covers_the_run() -> None:
    exporter = InMemorySpanExporter()
    tracer = ModelTracer.create(
        host="http://localhost:3000",
        public_key=SecretStr(f"pk-lf-test-{uuid.uuid4().hex}"),
        secret_key=SecretStr("sk-lf-test-not-a-secret"),
        content=False,
        span_exporter=exporter,
    )
    model = ScriptedModel(
        [completion(calls=[tool_call("echo", {"word": "yes"})]), completion("TEST answer")]
    )
    try:
        await _run(model, Tools(), tracer=tracer)
        tracer.flush()
        spans = list(exporter.get_finished_spans())
    finally:
        tracer.shutdown()

    (parent,) = [s for s in spans if s.name == "agent.test_agent"]
    chats = [s for s in spans if s.name == "llm.chat"]
    assert len(chats) == 2
    for chat in chats:
        assert chat.parent is not None and chat.parent.span_id == parent.context.span_id
    attributes = dict(parent.attributes or {})
    correlation = attributes["langfuse.observation.metadata.correlation_id"]
    assert attributes["langfuse.observation.metadata.steps"] == 2
    assert all(
        dict(chat.attributes or {})["langfuse.observation.metadata.correlation_id"] == correlation
        for chat in chats
    )
