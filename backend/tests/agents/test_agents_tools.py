"""The agents' tool registry (ADR-0023, task 7.6) on the test database: read tools over Aleksi's
seeded case file and the corpus, command tools under their agent mode, idempotency per turn and
call position, and no transaction open while the model answers."""

import json
from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest
from agent_support import (
    AS_OF,
    CountingSessions,
    ScriptedModel,
    agent_run,
    completion,
    last_tool_result,
    make_client,
    seed_chat_turn,
    tool_call,
    tool_context,
)
from sqlalchemy import select

from corpus_support import seed_section_version
from raindeer.agents.runtime import run_agent
from raindeer.agents.tools import (
    COMMAND_DESCRIPTIONS,
    CORPUS_TOOLS,
    READ_TOOLS,
    SectionArguments,
    Tool,
    command_tool,
    command_tools,
    redacted,
)
from raindeer.commands._framework import AgentMode, CommandServices
from raindeer.commands.create_draft import CreateDraft
from raindeer.db.models import EventRow
from raindeer.db.repositories import DraftRepository, FindingRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.drafts import DraftType
from raindeer.domain.findings import FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, DraftStatus
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.types import Message
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline
from raindeer.security.outbound import outbound_text
from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText, public_text

TOOLS = {tool.name: tool for tool in (*READ_TOOLS, *CORPUS_TOOLS)}


async def _aleksi(services: CommandServices) -> tuple[UUID, UUID, UUID]:
    """Aleksi's case file; his untracked deadline and the decision it comes from."""
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")
    async with open_view(services, user_id) as view:
        timeline = await load_timeline(view)
    (deadline,) = [
        e for e in timeline.entries if e.kind == "deadline" and e.status is DeadlineStatus.PROPOSED
    ]
    assert deadline.source_decision_id is not None
    return user_id, deadline.id, deadline.source_decision_id


async def _first_messages() -> list[Message]:
    question = await redacted("TEST pitäisikö minun valittaa?")
    return [
        Message("system", public_text("TEST instructions")),
        Message("user", outbound_text(public_text("TEST question: "), question)),
    ]


def _proposed_deadline_handle(messages: list[dict[str, Any]]) -> str:
    entries = last_tool_result(messages)["entries"]
    (entry,) = [e for e in entries if e["kind"] == "deadline" and e["status"] == "proposed"]
    handle: str = entry["id"]
    return handle


# --- the registry -------------------------------------------------------------------------------


def test_forbidden_commands_are_never_offered(services: CommandServices) -> None:
    offered = {tool.name for tool in command_tools(services)}
    allowed = {s.name for s in services.registry if s.agent_mode is not AgentMode.FORBIDDEN}
    assert offered == allowed
    for spec in services.registry:
        if spec.agent_mode is AgentMode.FORBIDDEN:
            with pytest.raises(ValueError, match="forbidden"):
                command_tool(spec)


def test_every_command_offered_to_agents_has_a_description(services: CommandServices) -> None:
    allowed = {s.name for s in services.registry if s.agent_mode is not AgentMode.FORBIDDEN}
    assert set(COMMAND_DESCRIPTIONS) == allowed


def test_a_command_tool_takes_the_commands_input(services: CommandServices) -> None:
    for tool in command_tools(services):
        assert tool.arguments is services.registry.get(tool.name).input


def test_tool_names_are_unique(services: CommandServices) -> None:
    names = [t.name for t in (*READ_TOOLS, *CORPUS_TOOLS, *command_tools(services))]
    assert len(names) == len(set(names))


# --- read tools ---------------------------------------------------------------------------------


async def test_a_read_tool_returns_redacted_json_with_handles(services: CommandServices) -> None:
    user_id, _, decision_id = await _aleksi(services)
    ctx = tool_context(services, user_id)
    tool: Tool[Any] = TOOLS["get_decision"]

    output = await tool.run(ctx, tool.arguments(decision_id=decision_id))

    assert isinstance(output.text, RedactedText)
    assert output.error is None
    assert ObjectRef(type=ObjectType.DECISION, id=decision_id) in output.objects
    data = json.loads(output.text)
    assert data["id"] == ctx.handles.handle(decision_id)
    assert str(decision_id) not in output.text


async def test_a_read_tool_answers_another_users_object_as_not_found(
    services: CommandServices,
) -> None:
    user_id, _, _ = await _aleksi(services)
    tool: Tool[Any] = TOOLS["get_decision"]

    output = await tool.run(tool_context(services, user_id), tool.arguments(decision_id=new_id()))

    assert output.error == "not_found"
    assert output.objects == ()


@pytest.mark.parametrize("name", ["list_deadlines", "list_facts", "list_drafts", "list_benefits"])
async def test_the_list_tools_return_the_objects_they_show(
    services: CommandServices, name: str
) -> None:
    user_id, _, _ = await _aleksi(services)
    ctx = tool_context(services, user_id)
    tool: Tool[Any] = TOOLS[name]

    output = await tool.run(ctx, tool.arguments())

    assert output.error is None
    for ref in output.objects:
        assert ctx.handles.handle(ref.id) in output.text


async def test_list_deadlines_leaves_the_timelines_events_out(services: CommandServices) -> None:
    # The events are for the timeline screen (task 10.7); every recorded agent request
    # predates them, so leaving them out keeps those requests the same.
    user_id, _, _ = await _aleksi(services)
    tool: Tool[Any] = TOOLS["list_deadlines"]

    output = await tool.run(tool_context(services, user_id), tool.arguments())

    assert set(json.loads(output.text)) == {"today", "entries"}


async def test_get_decision_returns_the_decision_and_its_deadlines(
    services: CommandServices,
) -> None:
    # A claim may name a due date the model read in the decision (task 7.11).
    user_id, deadline_id, decision_id = await _aleksi(services)
    tool: Tool[Any] = TOOLS["get_decision"]

    output = await tool.run(
        tool_context(services, user_id), tool.arguments(decision_id=decision_id)
    )

    assert ObjectRef(type=ObjectType.DECISION, id=decision_id) in output.objects
    assert ObjectRef(type=ObjectType.DEADLINE, id=deadline_id) in output.objects


async def test_get_section_returns_public_text(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        version = await seed_section_version(session, subsections=("TEST momentti Matti.",))
    ctx = tool_context(services)
    tool: Tool[Any] = TOOLS["get_section"]

    found = await tool.run(ctx, SectionArguments(statute_id="938/2014", section="38 §"))
    missing = await tool.run(ctx, SectionArguments(statute_id="938/2014", section="99"))

    assert isinstance(found.text, PublicText)
    data = json.loads(found.text)
    # Corpus text goes as it is: a name in a statute isn't redacted.
    assert data["subsections"] == ["TEST momentti Matti."]
    assert data["section_version_id"] == ctx.handles.handle(version.id)
    assert data["valid_from"] <= AS_OF.isoformat()
    assert json.loads(missing.text) == {"unserved": "not_found"}
    # What a legal claim may cite (task 7.11): the passage returned, none for an unserved one.
    assert [p.section_version_id for p in found.passages] == [version.id]
    assert missing.passages == ()


# --- command tools ------------------------------------------------------------------------------


async def test_a_direct_command_runs_as_the_agent(services: CommandServices) -> None:
    user_id, _, _ = await _aleksi(services)
    ctx = tool_context(services, user_id)
    tool = command_tool(services.registry.get("create_draft"))

    output = await tool.run(ctx, CreateDraft(type=DraftType.DATA_REQUEST))

    assert output.error is None
    assert json.loads(output.text)["outcome"] == "done"
    (draft_ref,) = output.objects
    async with services.session_factory() as session:
        event = (
            await session.execute(select(EventRow).where(EventRow.command == "create_draft"))
        ).scalar_one()
    assert (event.actor_kind, event.actor_id) == (ActorKind.AGENT, "test_agent")
    async with open_view(services, user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_ref.id)
    assert draft is not None and draft.status is DraftStatus.DRAFTING


@pytest.mark.parametrize("in_the_turn", [True, False])
async def test_discarding_tells_the_model_what_happened(
    services: CommandServices, in_the_turn: bool
) -> None:
    # discard_draft is a `propose` command that runs directly for an agent's own draft of the
    # thread: the tool reads which one happened from the result, not from the agent mode.
    user_id, _, _ = await _aleksi(services)
    ctx = tool_context(services, user_id)
    await seed_chat_turn(services, user_id, ctx.correlation_id)
    created_in = ctx if in_the_turn else replace(ctx, correlation_id=new_id())
    create = command_tool(services.registry.get("create_draft"))
    data_request = CreateDraft(type=DraftType.DATA_REQUEST)
    created = await create.run(replace(created_in, position=1), data_request)
    (draft_ref,) = created.objects
    discard = command_tool(services.registry.get("discard_draft"))

    output = await discard.run(replace(ctx, position=2), discard.arguments(draft_id=draft_ref.id))

    assert output.error is None
    assert json.loads(output.text)["outcome"] == ("done" if in_the_turn else "proposed")
    async with open_view(services, user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_ref.id)
    expected = DraftStatus.DISCARDED if in_the_turn else DraftStatus.DRAFTING
    assert draft is not None and draft.status is expected


async def test_a_command_refusal_goes_back_to_the_model(services: CommandServices) -> None:
    user_id, _, _ = await _aleksi(services)
    tool = command_tool(services.registry.get("track_deadline"))

    output = await tool.run(tool_context(services, user_id), tool.arguments(deadline_id=new_id()))

    assert output.error == "not_found"
    assert json.loads(output.text) == {"error": "not_found"}


async def test_a_run_proposes_tracking_the_deadline(
    services: CommandServices, sessions: CountingSessions
) -> None:
    # Aleksi's story (phase 7): the agent reads his deadlines and proposes tracking the
    # untracked one; the user confirms it later from the inbox.
    user_id, deadline_id, _ = await _aleksi(services)
    track = command_tool(services.registry.get("track_deadline"))
    open_during_answers: list[int] = []
    model = ScriptedModel(
        [
            completion(calls=[tool_call("list_deadlines", {}, "call_1")]),
            lambda messages: completion(
                calls=[
                    tool_call(
                        "track_deadline",
                        {"deadline_id": _proposed_deadline_handle(messages)},
                        "call_2",
                    )
                ]
            ),
            completion("TEST ehdotin määräajan seuraamista."),
        ],
        before_answer=lambda: open_during_answers.append(sessions.open),
    )
    run = agent_run([TOOLS["list_deadlines"], track], tool_context(services, user_id))

    async with make_client(model) as client:
        result = await run_agent(client, run, await _first_messages())

    # No transaction is open while the model answers (ADR-0023).
    assert open_during_answers == [0, 0, 0]
    assert result.text == "TEST ehdotin määräajan seuraamista."
    listed, proposed = result.tool_calls
    assert ObjectRef(type=ObjectType.DEADLINE, id=deadline_id) in listed.objects
    (finding_ref,) = proposed.objects
    assert finding_ref.type is ObjectType.FINDING
    assert last_tool_result(model.messages(2))["outcome"] == "proposed"
    async with open_view(services, user_id) as view:
        finding = await view.repo(FindingRepository).get(finding_ref.id)
        timeline = await load_timeline(view)
    assert finding is not None and finding.kind is FindingKind.AGENT_PROPOSAL
    assert finding.payload.agent == "test_agent"  # type: ignore[union-attr]
    assert finding.payload.command == "track_deadline"  # type: ignore[union-attr]
    # Proposed only: the deadline waits for the user.
    (entry,) = [e for e in timeline.entries if e.id == deadline_id]
    assert entry.status is DeadlineStatus.PROPOSED  # type: ignore[union-attr]


async def test_a_replayed_turn_does_not_act_twice(services: CommandServices) -> None:
    user_id, deadline_id, _ = await _aleksi(services)
    tool = command_tool(services.registry.get("track_deadline"))
    turn_id = new_id()
    outputs = []
    for _ in range(2):
        ctx = tool_context(services, user_id, turn_id=turn_id)
        call = tool.arguments(deadline_id=deadline_id)
        outputs.append(await tool.run(replace(ctx, position=2), call))
    other_position = await tool.run(
        replace(tool_context(services, user_id, turn_id=turn_id), position=3),
        tool.arguments(deadline_id=deadline_id),
    )

    first, again = (json.loads(o.text) for o in outputs)
    assert (first["replayed"], again["replayed"]) == (False, True)
    assert outputs[0].objects == outputs[1].objects
    # Another call position in the same turn is another call.
    assert json.loads(other_position.text)["replayed"] is False


def test_every_corpus_result_lists_its_passages() -> None:
    # What `search_corpus` and `expand` return is what a legal claim may cite (task 7.11).
    from datetime import date

    from raindeer.agents.tools import _passages
    from raindeer.corpus.tools import Passage, PassageLinks, PassageSearch, Unserved

    def passage(key: str) -> Passage:
        return Passage(
            section_version_id=new_id(),
            statute_id="938/2014",
            section_key=key,
            label=f"{key} §",
            heading=None,
            subsections=("TEST.",),
            valid_from=date(2015, 1, 1),
            valid_to=None,
            repealed=False,
        )

    first, second, third = passage("1"), passage("2"), passage("3")
    assert _passages(first) == (first,)
    assert _passages(PassageSearch(passages=(first, second), reranked=True)) == (first, second)
    links = PassageLinks(references=(first,), referenced_by=(second, third))
    assert _passages(links) == (first, second, third)
    assert _passages(Unserved.NOT_COVERED) == ()
