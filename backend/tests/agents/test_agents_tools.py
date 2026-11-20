"""The agents' tool registry (ADR-0023, task 7.6) on the test database: read tools over Aleksi's
seeded case file and the corpus, command tools under their agent mode, idempotency per turn and
call position, and no transaction open while the model answers."""

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from agent_support import (
    AS_OF,
    NOW,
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
from pydantic import ValidationError
from sqlalchemy import select

from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.agents import tools
from raindeer.agents.chat import CHAT_COMMANDS, chat_tools
from raindeer.agents.claims import simulation_values
from raindeer.agents.runtime import run_agent
from raindeer.agents.tools import (
    COMMAND_DESCRIPTIONS,
    CORPUS_TOOLS,
    READ_TOOLS,
    SCENARIO_TOOLS,
    SectionArguments,
    Tool,
    ToolOutput,
    ToolParameter,
    ToolSimulation,
    check_added_values,
    command_tool,
    command_tools,
    parameter_id,
    redacted,
    simulation_data,
    simulation_text,
)
from raindeer.commands._benefits import read_case_file
from raindeer.commands._framework import AgentMode, CommandServices
from raindeer.commands._scenarios import ScenarioRequest
from raindeer.commands.create_draft import CreateDraft
from raindeer.db.models import EventRow
from raindeer.db.repositories import DraftRepository, FindingRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import Parameter, ParameterUnit
from raindeer.domain.drafts import DraftType
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation
from raindeer.domain.findings import FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import ChangeRefusal, FreeChange, check_free_changes
from raindeer.domain.statuses import DeadlineStatus, DraftStatus
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules.assess import BENEFITS
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    free_change_limits,
    run_changes,
)
from raindeer.evals.rules import personas
from raindeer.evals.rules.support import served_parameters
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.types import Message
from raindeer.queries._view import open_view
from raindeer.queries.benefits import resolve_citations
from raindeer.queries.scenarios import preview_scenario, result_citations, result_view
from raindeer.queries.timeline import load_timeline
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security import pii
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


async def test_get_draft_leaves_the_pdfs_missing_characters_out(
    services: CommandServices,
) -> None:
    # They are for the draft page's download (task 9.7); every recorded agent request predates
    # them, so leaving them out keeps those requests the same.
    user_id, _, _ = await _aleksi(services)
    ctx = tool_context(services, user_id)
    create = command_tool(services.registry.get("create_draft"))
    (draft_ref,) = (await create.run(ctx, CreateDraft(type=DraftType.DATA_REQUEST))).objects
    tool: Tool[Any] = TOOLS["get_draft"]

    output = await tool.run(replace(ctx, position=2), tool.arguments(draft_id=draft_ref.id))

    assert output.error is None
    data = json.loads(output.text)
    assert data["id"] == ctx.handles.handle(draft_ref.id)
    assert "pdf_missing_characters" not in data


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


# --- the What if assistant's scenario tools (ADR-0033, task 11.4) -------------------------------

SCENARIOS = {tool.name: tool for tool in SCENARIO_TOOLS}
NOVEMBER = "2026-11-01"
TAKE_JOB = {
    "gross_monthly_pay": "1600.00",
    "work_time": "full_time",
    "start_month": NOVEMBER,
    "duration": "three_months",
    "replaces_current_job": True,
}
# A job and a move, the money as the model writes it.
JOB_AND_MOVE: list[dict[str, Any]] = [
    {
        "fact_key": "income.earned_monthly_gross",
        "value": "1600.00",
        "first_month": "2026-12-01",
        "months": 3,
    },
    {
        "fact_key": "situation.main",
        "value": "full_time_work",
        "first_month": "2026-12-01",
        "months": 3,
    },
    {"fact_key": "housing.rent_monthly", "value": 950, "first_month": "2027-01-01"},
    {"fact_key": "housing.municipality", "value": "091", "first_month": "2027-01-01"},
]


async def _aleksi_with_parameters(services: CommandServices) -> UUID:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    user_id, _, _ = await _aleksi(services)
    return user_id


def _only_simulation(output: ToolOutput) -> ToolSimulation:
    (found,) = output.results
    assert isinstance(found, ToolSimulation)
    return found


def _euros(money: Money | None) -> str | None:
    if money is None:
        return None
    sign = "-" if money.cents < 0 else ""
    return f"{sign}{abs(money.cents) // 100}.{abs(money.cents) % 100:02d}"


def test_the_scenario_tools_are_the_assistants_own() -> None:
    # R1: the chat agent's, explainer's and drafter's lists stay as recorded.
    assert [t.name for t in SCENARIO_TOOLS] == [
        "preview_scenario",
        "simulate_changes",
        "get_parameters",
        "find_municipality",
    ]
    others = {t.name for t in (*READ_TOOLS, *CORPUS_TOOLS)}
    assert not others & set(SCENARIOS)


def test_the_chat_agents_tool_list_has_no_scenario_tool(services: CommandServices) -> None:
    names = [t.name for t in chat_tools(services)]
    assert names == [
        *(t.name for t in (*READ_TOOLS, *CORPUS_TOOLS)),
        *CHAT_COMMANDS,
    ]


def test_preview_scenario_describes_every_input_of_every_type() -> None:
    description = SCENARIOS["preview_scenario"].description
    for spec in scenario_specs().values():
        assert spec.type in description
        for item in spec.inputs:
            assert item.name in description, (spec.type, item.name)


def test_simulate_changes_describes_every_fact_key_it_takes() -> None:
    description = SCENARIOS["simulate_changes"].description
    for key in free_change_limits(scenario_specs().values(), REFERENCE_TABLES):
        assert key in description


def test_get_parameters_takes_the_three_benefits() -> None:
    schema = SCENARIOS["get_parameters"].arguments.model_json_schema()
    assert set(schema["properties"]["benefit"]["enum"]) == {str(b) for b in BENEFITS}


async def test_preview_scenario_equals_the_preview_query(services: CommandServices) -> None:
    user_id = await _aleksi_with_parameters(services)
    ctx = tool_context(services, user_id)
    tool: Tool[Any] = SCENARIOS["preview_scenario"]

    output = await tool.run(ctx, tool.arguments(type="take_job", inputs=TAKE_JOB))

    assert output.error is None and output.objects == () and output.passages == ()
    assert isinstance(output.text, RedactedText)
    found = _only_simulation(output)
    simulation = found.simulation
    assert isinstance(simulation, CatalogSimulation)
    assert isinstance(found.result, ScenarioResult)
    request = ScenarioRequest(
        type=ScenarioType.TAKE_JOB,
        inputs={**TAKE_JOB, "gross_monthly_pay": Money(cents=160_000)},
    )
    # The inputs as the What if form sends them, so the answer can open the form with them.
    assert simulation.inputs == request.model_dump(mode="json")["inputs"]
    assert simulation.result == found.result.to_json()
    async with open_view(services, user_id) as view:
        expected = await preview_scenario(view, request)
        resolved = await resolve_citations(view, result_citations(found.result))
    assert result_view(found.result, resolved) == expected
    # The model reads the result under the simulation's handle, amounts in euros.
    data = json.loads(output.text)
    assert data["simulation"] == ctx.handles.handle(simulation.id)
    assert data["type"] == "take_job"
    assert list(data["months"]) == ["m1", "m2", "m3", "m4", "m5", "m6"]
    november = data["months"]["m2"]
    shown = expected.months[1]
    assert november["month"] == NOVEMBER
    assert november["housing_allowance"]["scenario"] == _euros(
        shown.benefits[1].scenario.amount.value if shown.benefits[1].scenario.amount else None
    )
    assert data["total_difference"] == _euros(
        expected.total_difference.value if expected.total_difference else None
    )
    assert data["what_changes"] == expected.what_changes


async def test_a_replayed_preview_names_the_same_simulation(services: CommandServices) -> None:
    user_id = await _aleksi_with_parameters(services)
    tool: Tool[Any] = SCENARIOS["preview_scenario"]
    turn_id = new_id()
    ids = []
    for position in (2, 2, 3):
        ctx = replace(tool_context(services, user_id, turn_id=turn_id), position=position)
        output = await tool.run(ctx, tool.arguments(type="take_job", inputs=TAKE_JOB))
        ids.append(_only_simulation(output).simulation.id)
    assert ids[0] == ids[1] != ids[2]


@pytest.mark.parametrize(
    ("changes", "input_name"),
    [
        ({"gross_monthly_pay": "25000"}, "gross_monthly_pay"),
        ({"gross_monthly_pay": "1600.005"}, "gross_monthly_pay"),
        ({"gross_monthly_pay": "noin tonni"}, "gross_monthly_pay"),
        # Its cents overflow the decimal context: a refusal, not a failed run.
        ({"gross_monthly_pay": "1e999999"}, "gross_monthly_pay"),
        ({"gross_monthly_pay": True}, "gross_monthly_pay"),
        ({"work_time": "nights"}, "work_time"),
        ({"start_month": "2027-06-01"}, "start_month"),
        ({"start_month": "marraskuu"}, "start_month"),
        ({"bonus": 3}, "bonus"),
        ({"duration": None}, "duration"),
    ],
    ids=[
        "above the limit",
        "a part of a cent",
        "not a number",
        "an overflow",
        "a boolean",
        "not a choice",
        "too far ahead",
        "not a month",
        "unknown",
        "missing",
    ],
)
async def test_a_refused_input_goes_back_naming_it(
    services: CommandServices, changes: dict[str, Any], input_name: str
) -> None:
    user_id = await _aleksi_with_parameters(services)
    inputs = {k: v for k, v in (TAKE_JOB | changes).items() if v is not None}
    tool: Tool[Any] = SCENARIOS["preview_scenario"]

    output = await tool.run(
        tool_context(services, user_id), tool.arguments(type="take_job", inputs=inputs)
    )

    assert output.error == "invalid_input"
    assert output.results == ()
    data = json.loads(output.text)
    assert (data["error"], data["input"]) == ("invalid_input", input_name)
    assert data["reason"]


async def test_simulate_changes_runs_the_engine_on_the_changes(services: CommandServices) -> None:
    user_id = await _aleksi_with_parameters(services)
    ctx = tool_context(services, user_id)
    tool: Tool[Any] = SCENARIOS["simulate_changes"]

    output = await tool.run(ctx, tool.arguments(changes=JOB_AND_MOVE))

    assert output.error is None and output.objects == ()
    found = _only_simulation(output)
    assert isinstance(found.simulation, ChangesSimulation)
    assert isinstance(found.result, ChangesResult)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    as_written = [
        change | {"value": 1600} if change["value"] == "1600.00" else change
        for change in JOB_AND_MOVE
    ]
    async with open_view(services, user_id) as view:
        case = await read_case_file(view.session, view.cipher)
        parameters = await CorpusRepository(view.session).reviewed_parameter_periods()
    baseline = baseline_from_case(case, AS_OF.replace(day=1), parameters, REFERENCE_TABLES)
    changes = check_free_changes(as_written, limits, baseline.current_month)
    assert found.simulation.changes == changes
    assert found.result == run_changes(changes, baseline, parameters, REFERENCE_TABLES)
    data = json.loads(output.text)
    assert data["simulation"] == ctx.handles.handle(found.simulation.id)
    assert "type" not in data and "what_changes" not in data
    assert data["total_difference"] == _euros(found.result.total_difference)
    assert [c["fact_key"] for c in data["changes"]] == [c["fact_key"] for c in JOB_AND_MOVE]
    assert data["changes"][0]["value"] == "1600.00"


@pytest.mark.parametrize(
    ("changes", "index", "field"),
    [
        ([], None, "changes"),
        ([{**JOB_AND_MOVE[2], "fact_key": "housing.sauna"}], 0, "fact_key"),
        ([JOB_AND_MOVE[2], {**JOB_AND_MOVE[3], "first_month": "2027-09-01"}], 1, "first_month"),
        ([{**JOB_AND_MOVE[0], "value": "1600.505"}], 0, "value"),
        ([{**JOB_AND_MOVE[0], "value": "tuhat"}], 0, "value"),
        # Its cents would overflow the decimal context: the check names it.
        ([{**JOB_AND_MOVE[0], "value": "1e999999"}], 0, "value"),
        ([{**JOB_AND_MOVE[2], "value": "-1e999999"}], 0, "value"),
        ([{**JOB_AND_MOVE[3], "mode": "add"}], 0, "mode"),
        ([{**JOB_AND_MOVE[0], "months": 9}], 0, "months"),
        # L2: an addition is checked with the value it is added to (812.50 EUR of wages).
        ([JOB_AND_MOVE[2], {**JOB_AND_MOVE[0], "mode": "add", "value": "19500"}], 1, "value"),
        ([{**JOB_AND_MOVE[2], "mode": "add", "value": 9500}], 0, "value"),
    ],
    ids=[
        "none",
        "unknown fact",
        "month outside",
        "a part of a cent",
        "not a number",
        "an overflow",
        "a negative overflow",
        "add to a code",
        "too many months",
        "added wages above the limit",
        "added rent above the limit",
    ],
)
async def test_a_refused_change_goes_back_naming_its_position_and_field(
    services: CommandServices, changes: list[dict[str, Any]], index: int | None, field: str
) -> None:
    user_id = await _aleksi_with_parameters(services)
    tool: Tool[Any] = SCENARIOS["simulate_changes"]

    output = await tool.run(tool_context(services, user_id), tool.arguments(changes=changes))

    assert output.error == "invalid_change"
    assert output.results == ()
    data = json.loads(output.text)
    assert (data["error"], data.get("change"), data["field"]) == ("invalid_change", index, field)
    assert data["reason"]


async def test_an_addition_within_the_limit_is_simulated(services: CommandServices) -> None:
    user_id = await _aleksi_with_parameters(services)
    tool: Tool[Any] = SCENARIOS["simulate_changes"]
    second_job = {**JOB_AND_MOVE[0], "mode": "add", "value": "19000"}

    output = await tool.run(tool_context(services, user_id), tool.arguments(changes=[second_job]))

    found = _only_simulation(output)
    december = found.result.months[2]
    assert december.scenario_wages == Money(cents=81_250 + 1_900_000)


def test_an_addition_is_checked_with_the_value_it_is_added_to() -> None:
    # L2 (task 11.2's review): the engine checks the change as given, the tool the result.
    case = personas.PersonaCaseFile("aleksi").case()
    baseline = baseline_from_case(case, AS_OF.replace(day=1), served_parameters(), REFERENCE_TABLES)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    rent = baseline.months[0].inputs
    assert rent is not None and rent.rent.value == Money(cents=78_000)

    def changes(value: int, key: str = "housing.rent_monthly") -> tuple[FreeChange, ...]:
        given = [{"fact_key": key, "mode": "add", "value": value, "first_month": NOVEMBER}]
        return check_free_changes(given, limits, baseline.current_month)

    check_added_values(changes(9_220), baseline, limits)
    with pytest.raises(ChangeRefusal) as refused:
        check_added_values(changes(9_221), baseline, limits)
    assert (refused.value.index, refused.value.field) == (0, "value")
    check_added_values(changes(9, "household.adults"), baseline, limits)
    with pytest.raises(ChangeRefusal):
        check_added_values(changes(10, "household.adults"), baseline, limits)
    # A set change is the engine's to check, on the value given.
    given = [{"fact_key": "housing.rent_monthly", "value": 10_000, "first_month": NOVEMBER}]
    check_added_values(check_free_changes(given, limits, baseline.current_month), baseline, limits)


def test_a_simulations_output_holds_every_slots_value() -> None:
    # The slots a calculation claim may name read the amounts the model was shown.
    case = personas.PersonaCaseFile("aleksi").case()
    parameters = served_parameters()
    baseline = baseline_from_case(case, AS_OF.replace(day=1), parameters, REFERENCE_TABLES)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    as_written = [c | {"value": 1600} if c["value"] == "1600.00" else c for c in JOB_AND_MOVE]
    changes = check_free_changes(as_written, limits, baseline.current_month)
    result = run_changes(changes, baseline, parameters, REFERENCE_TABLES)

    data = simulation_data("ref-1", result)

    assert data["simulation"] == "ref-1"
    values = simulation_values(result)
    assert values
    for name, value in values.items():
        path = name.removeprefix("simulation.").split(".")
        found: Any = data if path == ["total_difference"] else data["months"]
        for key in path:
            found = found[key]
        assert isinstance(value.value, MoneyValue)
        assert found == _euros(value.value.value), name
    # Each assumption code with the benefits whose traces list it.
    expected: dict[str, set[str]] = {}
    for item in result.traces:
        for code in {*item.baseline.assumptions, *item.scenario.assumptions}:
            expected.setdefault(str(code), set()).add(str(item.benefit))
    assert {code: set(benefits) for code, benefits in data["assumptions"].items()} == expected
    assert list(data["assumptions"]) == sorted(expected)


async def test_a_handle_redaction_takes_for_a_name_moves_to_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Redaction takes a handle for a name by its context (task 11.4): here, whenever it leads.
    case = personas.PersonaCaseFile("aleksi").case()
    parameters = served_parameters()
    baseline = baseline_from_case(case, AS_OF.replace(day=1), parameters, REFERENCE_TABLES)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    changes = check_free_changes([JOB_AND_MOVE[2]], limits, baseline.current_month)
    result = run_changes(changes, baseline, parameters, REFERENCE_TABLES)

    def leading_handle_taken(text: str) -> RedactedText:
        if text.startswith('{"simulation": "ref-7"'):
            text = text.replace('"ref-7"', '"[NAME]"', 1)
        return pii.redact(text)

    monkeypatch.setattr(tools, "redact", leading_handle_taken)
    text = await simulation_text("ref-7", result)

    data = json.loads(text)
    assert list(data)[-1] == "simulation" and data["simulation"] == "ref-7"
    assert data == simulation_data("ref-7", result)
    # A handle kept where it leads stays there.
    assert next(iter(json.loads(await simulation_text("ref-8", result)))) == "simulation"


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("Vaasa", [("905", "Vaasa")]),
        # The case and the spaces around a name don't matter.
        ("  helsinki ", [("091", "Helsinki")]),
        # A name's start gives every municipality it starts, at most five.
        ("Kauha", [("232", "Kauhajoki"), ("233", "Kauhava")]),
        ("Tukholma", []),
        ("   ", []),
        # The case file holds the number (task Q.4, est-04): it finds its own municipality.
        ("905", [("905", "Vaasa")]),
        # A number written without its leading zero.
        ("91", [("091", "Helsinki")]),
        ("999", []),
    ],
    ids=[
        "exact",
        "case-and-spaces",
        "start",
        "none",
        "blank",
        "number",
        "short-number",
        "no-number",
    ],
)
async def test_find_municipality_gives_a_places_three_digit_number(
    services: CommandServices, name: str, found: list[tuple[str, str]]
) -> None:
    # L10, task 11.10a: the number from the engine's reference table, not the model's memory.
    tool: Tool[Any] = SCENARIOS["find_municipality"]

    output = await tool.run(tool_context(services), tool.arguments(name=name))

    assert output.error is None and output.objects == () and output.results == ()
    data = json.loads(output.text)
    assert [(m["municipality"], m["name"]) for m in data["municipalities"]] == found


@pytest.mark.parametrize(
    ("name", "group"),
    [
        ("Helsinki", "group_1"),
        ("905", "group_3"),
        # Åland has no group (D16).
        ("Brändö", None),
    ],
)
async def test_find_municipality_gives_the_housing_allowance_group(
    services: CommandServices, name: str, group: str | None
) -> None:
    # Task Q.4: the group names the max_costs parameter (group_N), from the engine's own table.
    tool: Tool[Any] = SCENARIOS["find_municipality"]

    output = await tool.run(tool_context(services), tool.arguments(name=name))

    [found] = json.loads(output.text)["municipalities"]
    assert found["housing_allowance_group"] == group


def test_find_municipality_takes_a_name() -> None:
    tool: Tool[Any] = SCENARIOS["find_municipality"]
    with pytest.raises(ValidationError):
        tool.arguments(name="")


async def test_get_parameters_returns_the_reviewed_parameters_in_force(
    services: CommandServices,
) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
        corpus = CorpusRepository(session)
        in_force = await corpus.reviewed_parameters(AS_OF.replace(day=1))
        # Neither an unreviewed parameter nor a later period is served.
        for name, valid_from, reviewed in [
            ("housing_allowance.test_unreviewed", date(2026, 1, 1), False),
            ("housing_allowance.test_later", date(2026, 11, 1), True),
        ]:
            await corpus.add_parameter(
                Parameter(
                    id=new_id(),
                    created_at=NOW,
                    updated_at=NOW,
                    name=name,
                    value=Decimal(1),
                    unit=ParameterUnit.EUR,
                    valid_from=valid_from,
                    source=in_force[0].source,
                    source_quote="TEST",
                    reviewed_by="owner" if reviewed else None,
                    reviewed_on=date(2026, 1, 2) if reviewed else None,
                    notes=None,
                )
            )
    ctx = tool_context(services)
    tool: Tool[Any] = SCENARIOS["get_parameters"]

    output = await tool.run(ctx, tool.arguments(benefit="housing_allowance"))

    assert output.error is None and output.objects == ()
    # Corpus data (ADR-0021): public, as a corpus tool's passages are.
    assert isinstance(output.text, PublicText)
    expected = [p for p in in_force if p.name.startswith("housing_allowance.")]
    assert expected
    found = [r for r in output.results if isinstance(r, ToolParameter)]
    assert [r.parameter for r in found] == expected
    data = json.loads(output.text)
    assert data["benefit"] == "housing_allowance" and data["month"] == "2026-10-01"
    shown = data["parameters"]
    assert [p["name"] for p in shown] == [p.name for p in expected]
    for item, result in zip(shown, found, strict=True):
        assert item["id"] == ctx.handles.handle(result.id)
        assert result.id == parameter_id(result.parameter)
        assert Decimal(item["value"]) == result.parameter.value
        assert item["unit"] == result.parameter.unit
        assert item["valid_from"] == result.parameter.valid_from.isoformat()
        assert item["source"]["kind"] in ("corpus", "external")
    corpus_sourced = next(i for i in shown if i["source"]["kind"] == "corpus")
    assert corpus_sourced["source"]["section_version_id"].startswith("ref-")


async def test_the_scenario_tools_results_reach_the_runs_evidence(
    services: CommandServices,
) -> None:
    user_id = await _aleksi_with_parameters(services)
    model = ScriptedModel(
        [
            completion(calls=[tool_call("simulate_changes", {"changes": JOB_AND_MOVE}, "c1")]),
            completion(calls=[tool_call("get_parameters", {"benefit": "yleistuki"}, "c2")]),
            completion("TEST vastaus."),
        ]
    )
    run = agent_run(list(SCENARIO_TOOLS), tool_context(services, user_id))

    async with make_client(model) as client:
        result = await run_agent(client, run, await _first_messages())

    simulated, parameters = result.tool_calls
    assert (simulated.objects, simulated.error) == ((), None)
    assert (parameters.objects, parameters.error) == ((), None)
    (found,) = result.evidence.simulations.values()
    shown = last_tool_result(model.messages(1))
    assert shown["simulation"] == run.context.handles.handle(found.simulation.id)
    assert result.evidence.parameters
    assert all(
        p.parameter.name.startswith("yleistuki.") for p in result.evidence.parameters.values()
    )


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
