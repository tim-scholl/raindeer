"""POST /v1/chat and the chat threads over HTTP (ADR-0023, task 7.13), against a scripted model:
the stream's parts in the examples' order, a replay under the same key, refusals as statuses
before any stream, and the threads as stored; and the What if assistant on the same stream
(ADR-0033, task 11.6)."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from query_support import FixedClock, register
from test_queries_agents_examples import check_sequence, parse_stream

from agents.agent_support import completion, tool_call
from agents.chat_support import (
    Aleksi,
    Gateway,
    chat_models,
    claims,
    in_view,
    seed_aleksi,
    text,
    tool_results,
)
from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.api.chat import TURN_TIMEOUT, get_chat_models
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType
from raindeer.llm.aliases import Alias

QUESTION = "TEST Voinko valittaa tästä päätöksestä?"


@pytest.fixture
async def aleksi(services: CommandServices, sign_in: Callable[[UUID], None]) -> Aleksi:
    seeded = await seed_aleksi(services)
    sign_in(seeded.user_id)
    return seeded


def _use(app: FastAPI, gateway: Gateway) -> None:
    app.dependency_overrides[get_chat_models] = lambda: chat_models(gateway)


def _body(aleksi: Aleksi, message: str = QUESTION, **extra: Any) -> dict[str, Any]:
    context = {"type": "decision", "id": str(aleksi.decision_id)}
    return {"context": context, "message": message, "locale": "fi", **extra}


async def _post(
    client: httpx.AsyncClient, body: dict[str, Any], key: UUID | None = None
) -> httpx.Response:
    return await client.post(
        "/v1/chat", json=body, headers={"Idempotency-Key": str(key or new_id())}
    )


def _answering() -> Gateway:
    """One get_section call, a prose answer, then a supported legal and a removed case claim."""

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        section = json.loads(next(m for m in messages if m["role"] == "tool")["content"])
        return claims(
            {
                "kind": "legal",
                "parts": [text("TUKEE Valitus tehdään muutoksenhakulautakunnalle.")],
                "cites": [section["section_version_id"]],
            },
            {
                "kind": "case",
                "parts": [text("Kela maksaa aina.")],
                "cites": [in_view(messages)["id"]],
            },
        )

    return Gateway(
        [
            completion(
                calls=[tool_call("get_section", {"statute_id": "938/2014", "section": "34"})]
            ),
            completion("TEST Voit valittaa lautakunnalle."),
            written,
        ]
    )


async def _section_34(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_section_version(session, key="34", subsections=("TEST valitus.",))


# --- the stream ----------------------------------------------------------------------------------


async def test_an_answer_streams_progress_then_the_verified_answer(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, aleksi: Aleksi
) -> None:
    await _section_34(services)
    _use(app, _answering())

    response = await _post(client, _body(aleksi))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    parts = parse_stream(response.content)
    check_sequence(parts)
    assert [p.type for p in parts] == [
        "start",
        "data-user-message",
        "data-status",
        "data-status",
        "data-tool",
        "data-status",
        "data-answer",
        "finish",
    ]
    statuses = [p.data.status.value for p in parts if p.type == "data-status"]
    assert statuses == ["thinking", "searching", "checking"]
    (tool,) = [p for p in parts if p.type == "data-tool"]
    assert (tool.id, tool.data.name, tool.data.objects) == ("call-1", "get_section", [])
    answer = parts[-2].data
    assert answer.kind.value == "answer" and answer.removed_claims == 1
    (claim,) = answer.claims
    (citation,) = claim.citations
    assert citation.type == "section_version"
    assert (citation.statute_id, citation.label) == ("938/2014", "34 §")

    # The thread holds the question and the answer as the stream showed it.
    user_message = parts[1].data
    detail = (await client.get(f"/v1/chat/threads/{user_message.thread_id}")).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["text"] == QUESTION
    assert detail["messages"][1]["id"] == str(parts[0].message_id)
    assert detail["messages"][1]["answer"] == answer.model_dump(mode="json")


async def test_the_same_key_replays_the_recorded_turn(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, aleksi: Aleksi
) -> None:
    await _section_34(services)
    gateway = _answering()
    _use(app, gateway)
    key = new_id()
    first = parse_stream((await _post(client, _body(aleksi), key)).content)
    calls = len(gateway.bodies)

    replayed = parse_stream((await _post(client, _body(aleksi), key)).content)

    assert [p.type for p in replayed] == ["start", "data-user-message", "data-answer", "finish"]
    assert replayed[0] == first[0] and replayed[1] == first[1]
    assert replayed[2] == first[-2]
    assert len(gateway.bodies) == calls


async def test_an_out_of_scope_question_streams_the_referral_alone(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    gateway = Gateway([], route={"in_scope": False, "referral": "legal_aid"})
    _use(app, gateway)

    parts = parse_stream(
        (await _post(client, _body(aleksi, "TEST Riita vuokranantajan kanssa"))).content
    )

    check_sequence(parts)
    assert [p.type for p in parts] == [
        "start",
        "data-user-message",
        "data-status",
        "data-answer",
        "finish",
    ]
    answer = parts[-2].data
    assert (answer.kind.value, answer.referral.code) == ("referral", "legal_aid")
    assert answer.claims == [] and answer.objects == []
    assert gateway.calls(Alias.EXPLAIN) == []


async def test_a_model_error_ends_the_stream_and_stores_a_failed_turn(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    _use(app, Gateway([], status=503))
    key = new_id()

    parts = parse_stream((await _post(client, _body(aleksi), key)).content)

    check_sequence(parts)
    assert [p.type for p in parts][-1] == "error"
    assert parts[-1].error_text.value == "model_unavailable"
    thread = parts[1].data.thread_id
    detail = (await client.get(f"/v1/chat/threads/{thread}")).json()
    assert [(m["role"], m["status"], m["answer"]) for m in detail["messages"]] == [
        ("user", "complete", None),
        ("assistant", "failed", None),
    ]
    # Its key replays the failure; "try again" sends the question under a new key.
    replayed = parse_stream((await _post(client, _body(aleksi), key)).content)
    assert [p.type for p in replayed] == ["start", "data-user-message", "error"]
    assert replayed[-1].error_text.value == "model_unavailable"


# --- refusals before the stream ------------------------------------------------------------------


async def test_a_turn_still_running_is_409_until_it_times_out(
    client: httpx.AsyncClient, services: CommandServices, clock: FixedClock, aleksi: Aleksi
) -> None:
    key = new_id()
    body = _body(aleksi)
    # The question of a turn whose answer isn't recorded: running, or its process died.
    await dispatch(
        services,
        "post_chat_message",
        body,
        actor=Actor.user(aleksi.user_id),
        user_id=aleksi.user_id,
        idempotency_key=key,
    )

    running = await _post(client, body, key)
    assert (running.status_code, running.json()) == (409, {"detail": "turn_running"})

    clock.value += TURN_TIMEOUT + timedelta(seconds=1)
    parts = parse_stream((await _post(client, body, key)).content)
    assert [p.type for p in parts] == ["start", "data-user-message", "error"]
    assert parts[-1].error_text.value == "agent_failed"


async def test_the_same_key_with_another_question_is_a_conflict(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    _use(app, Gateway([], route={"in_scope": False, "referral": "tax"}))
    key = new_id()
    await _post(client, _body(aleksi), key)

    response = await _post(client, _body(aleksi, "TEST toinen kysymys"), key)

    assert (response.status_code, response.json()) == (409, {"detail": "idempotency_conflict"})


async def test_an_unknown_thread_or_context_is_404(
    client: httpx.AsyncClient, services: CommandServices, aleksi: Aleksi
) -> None:
    unknown = [
        {"thread_id": str(new_id()), "message": QUESTION, "locale": "fi"},
        {"context": {"type": "decision", "id": str(new_id())}, "message": QUESTION, "locale": "fi"},
    ]
    for body in unknown:
        response = await _post(client, body)
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/json"
    # Another user's thread or context is not found either: test_commands_chat.py.


async def test_another_context_in_a_thread_is_422(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    _use(app, Gateway([], route={"in_scope": False, "referral": "tax"}))
    first = parse_stream((await _post(client, _body(aleksi))).content)
    thread = first[1].data.thread_id

    response = await _post(
        client,
        {
            "thread_id": str(thread),
            "context": {"type": "deadline", "id": str(aleksi.deadline_id)},
            "message": QUESTION,
            "locale": "fi",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": ["body", "context"], "type": "context_mismatch"}]


# --- the threads ---------------------------------------------------------------------------------


async def test_threads_are_listed_most_recently_active_first(
    app: FastAPI,
    client: httpx.AsyncClient,
    clock: FixedClock,
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    aleksi: Aleksi,
) -> None:
    _use(app, Gateway([], route={"in_scope": False, "referral": "tax"}))
    on_decision = parse_stream((await _post(client, _body(aleksi))).content)[1].data.thread_id
    clock.value += timedelta(minutes=1)
    without = {"message": QUESTION, "locale": "fi"}
    elsewhere = parse_stream((await _post(client, without)).content)[1].data.thread_id

    listed = (await client.get("/v1/chat/threads")).json()["threads"]
    assert [t["id"] for t in listed] == [str(elsewhere), str(on_decision)]
    assert [t["message_count"] for t in listed] == [2, 2]
    assert listed[1]["context_object"] == {"type": "decision", "id": str(aleksi.decision_id)}

    filtered = await client.get(
        "/v1/chat/threads",
        params={"context_type": ObjectType.DECISION.value, "context_id": str(aleksi.decision_id)},
    )
    assert [t["id"] for t in filtered.json()["threads"]] == [str(on_decision)]
    half = await client.get("/v1/chat/threads", params={"context_type": "decision"})
    assert half.status_code == 422

    # Another user sees none of them.
    sign_in(await register(services))
    assert (await client.get("/v1/chat/threads")).json() == {"threads": []}
    assert (await client.get(f"/v1/chat/threads/{on_decision}")).status_code == 404


# --- the What if assistant (ADR-0033, task 11.6) -------------------------------------------------

TAKE_JOB = {
    "gross_monthly_pay": "1600.00",
    "work_time": "full_time",
    "start_month": "2026-12-01",
    "duration": "three_months",
    "replaces_current_job": True,
}


def _what_if(message: str = QUESTION, **extra: Any) -> dict[str, Any]:
    return {"message": message, "locale": "fi", "agent": "what_if", **extra}


def _simulating() -> Gateway:
    """A preview of the job, a prose answer, then one supported claim on the simulation."""

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        (simulated,) = [r for r in tool_results(messages) if "simulation" in r]
        handle = simulated["simulation"]
        claim = {
            "kind": "calculation",
            "parts": [
                text("TUKEE Muutos kuudessa kuukaudessa: "),
                {"type": "slot", "slot": "simulation.total_difference", "ref": handle},
            ],
            "cites": [handle],
        }
        return completion(json.dumps({"claims": [claim], "estimates": []}))

    preview = {"type": "take_job", "inputs": TAKE_JOB}
    return Gateway(
        [
            completion(calls=[tool_call("preview_scenario", preview)]),
            completion("TEST Tuet muuttuisivat."),
            written,
        ]
    )


async def test_a_what_if_question_streams_the_answer_with_its_simulation(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, aleksi: Aleksi
) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    gateway = _simulating()
    _use(app, gateway)
    key = new_id()

    response = await _post(client, _what_if(), key)

    assert response.status_code == 200
    parts = parse_stream(response.content)
    check_sequence(parts)
    assert [p.type for p in parts] == [
        "start",
        "data-user-message",
        "data-status",
        "data-status",
        "data-tool",
        "data-status",
        "data-answer",
        "finish",
    ]
    assert parts[4].data.name == "preview_scenario"
    answer = parts[-2].data
    (simulation,) = answer.simulations
    assert simulation.kind == "catalog" and simulation.type.value == "take_job"
    (claim,) = answer.claims
    assert claim.citations[0].type == "calculation"
    # The simulation is the preview's on its inputs, month by month.
    preview = await client.post(
        "/v1/scenarios/preview",
        json={"type": "take_job", "inputs": simulation.model_dump(mode="json")["inputs"]},
    )
    assert preview.status_code == 200
    assert simulation.result.model_dump(mode="json") == preview.json()
    thread = parts[1].data.thread_id
    listed = (await client.get("/v1/chat/threads", params={"agent": "what_if"})).json()
    assert [t["id"] for t in listed["threads"]] == [str(thread)]

    # Its key replays the recorded turn without a model call.
    calls = len(gateway.bodies)
    replayed = parse_stream((await _post(client, _what_if(), key)).content)
    assert [p.type for p in replayed] == ["start", "data-user-message", "data-answer", "finish"]
    assert replayed[2] == parts[-2] and len(gateway.bodies) == calls
    assert gateway.calls(Alias.EXPLAIN) == []


async def test_a_failed_what_if_turn_stores_its_code_and_replays_it(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    _use(app, Gateway([], status=503))
    key = new_id()

    parts = parse_stream((await _post(client, _what_if(), key)).content)

    check_sequence(parts)
    assert parts[-1].type == "error" and parts[-1].error_text.value == "model_unavailable"
    detail = (await client.get(f"/v1/chat/threads/{parts[1].data.thread_id}")).json()
    assert [(m["role"], m["status"]) for m in detail["messages"]] == [
        ("user", "complete"),
        ("assistant", "failed"),
    ]
    replayed = parse_stream((await _post(client, _what_if(), key)).content)
    assert [p.type for p in replayed] == ["start", "data-user-message", "error"]
    assert replayed[-1].error_text.value == "model_unavailable"


async def test_a_what_if_referral_streams_the_referral_alone(
    app: FastAPI, client: httpx.AsyncClient, aleksi: Aleksi
) -> None:
    gateway = Gateway([], route={"in_scope": False, "referral": "tax"})
    _use(app, gateway)

    parts = parse_stream((await _post(client, _what_if("TEST Paljonko veroa?"))).content)

    assert [p.type for p in parts] == [
        "start",
        "data-user-message",
        "data-status",
        "data-answer",
        "finish",
    ]
    answer = parts[-2].data
    assert answer.referral.code == "tax" and answer.claims == [] and answer.simulations == []
    (route,) = gateway.calls(Alias.SMALL)
    # The What if assistant's own scope check, not the chat agent's.
    assert "What if assistant" in route["messages"][0]["content"]
