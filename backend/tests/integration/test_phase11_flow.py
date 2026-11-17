"""Phase 11 end to end: the What if assistant over HTTP with a signed token, on replayed cassettes.

Aleksi's case file is seeded and, on the persona's seeding day, he asks the What if assistant
four questions in threads of their own: a job he takes (answered with the engine's simulation,
equal month by month to `POST /v1/scenarios/preview` on its inputs, which the form opens with),
a job and a move together (through `simulate_changes`), a subtenant's rent (an AI estimate) and
the tax on his pay (a referral). The turns write nothing but their chat messages. The threads are
listed by their agent and read back, the decision chat on the same file still answers, and the
export bundle (schema 8) holds the What if answers.

Each What if turn replays task 11.6's cassette (`just record-what-if`, recorded through
`ask_case` on a fresh seeding); the decision chat replays task 7.13's (`just record-chat`). As
in the phase 7 flow, the story runs inside one transaction that is rolled back, since the agents
read the shared legal corpus and the reviewed parameters.
"""

import base64
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from integration_support import KEY
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk, signed_token
from queries.test_queries_agents_examples import check_sequence, parse_stream
from raindeer.api.app import create_app
from raindeer.api.chat import AnswerPart, get_chat_models
from raindeer.api.deps import get_command_services
from raindeer.commands._framework import CommandServices, FrozenClock
from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.evals.agents import chat_cases
from raindeer.evals.agents.chat_cases import chat_body, context_ref
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import SEED_TIME, load_persona, seed_persona
from raindeer.evals.what_if import chat_cases as what_if_cases
from raindeer.evals.what_if.chat_cases import (
    CASSETTES_DIR,
    WhatIfCase,
    case_rows,
    read_outcomes,
    seed_reviewed_parameters,
)
from raindeer.llm.client import LlmClient
from raindeer.queries.chat import ChatAnswer

SETTINGS: Final = replay_settings()
SUB: Final = "TEST-phase11-aleksi"
PERSONA: Final = load_persona("aleksi")
WHAT_IF: Final = {case.name: case for case in what_if_cases.CASES}
(DECISION_CHAT,) = [case for case in chat_cases.CASES if case.name == "aleksi-appeal-time"]
RECORDED: Final = read_outcomes()


@pytest.fixture
async def factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def stub() -> Iterator[JwksStub]:
    with jwks_server(public_jwk(KEY)) as stub:
        yield stub


class Story:
    """The app over HTTP for the seeded subject; each turn answered from its own cassette."""

    def __init__(self, app: FastAPI, client: httpx.AsyncClient) -> None:
        self.app = app
        self.client = client
        self.headers = {"Authorization": f"Bearer {signed_token(KEY, sub=SUB)}"}

    async def get(self, path: str, **params: str) -> Any:
        response = await self.client.get(path, params=params, headers=self.headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response.json()

    async def post(self, path: str, body: dict[str, Any]) -> Any:
        headers = {**self.headers, "Idempotency-Key": str(new_id())}
        response = await self.client.post(path, json=body, headers=headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response

    async def chat(self, body: dict[str, Any], llm: LlmClient) -> list[Any]:
        """One turn, answered by `llm`; the stream ends when the turn is recorded."""
        self.app.dependency_overrides[get_chat_models] = lambda: chat_cases.models_of(llm)
        try:
            return parse_stream((await self.post("/v1/chat", body)).content)
        finally:
            del self.app.dependency_overrides[get_chat_models]


async def test_the_what_if_assistant_answers_on_aleksis_file(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    stub: JwksStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `create_app` configures logging with cached loggers (as in the phase 7 flow).
    monkeypatch.setattr("raindeer.api.app.configure_logging", lambda level: None)
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    await seed_reviewed_parameters(factory)
    seeded_on = datetime.combine(PERSONA.seeded_on, SEED_TIME, UTC)
    services = replace(services_on(factory), clock=FrozenClock(seeded_on))
    user_id = await seed_persona(services, PERSONA, SUB)

    app = create_app(
        Settings(
            database_url=migrated_database,  # type: ignore[arg-type]
            master_key=base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
            oidc_issuer=ISSUER,
            oidc_jwks_url=stub.url,
        )
    )
    app.dependency_overrides[get_command_services] = lambda: services
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        story = Story(app, client)
        rows_before = await case_rows(services, user_id)
        job = await _takes_a_job(story)
        combined = await _job_and_move(story)
        estimate = await _subtenant(story)
        referral = await _tax_on_pay(story)
        # The turns wrote their chat messages and nothing else (ADR-0033).
        assert await case_rows(services, user_id) == rows_before
        threads = {job, combined, estimate, referral}
        await _threads(story, threads)
        decision_thread = await _decision_chat(story, services, user_id)
        await _export(story, threads, decision_thread)


# --- the What if turns ---------------------------------------------------------------------------


async def _ask(story: Story, case: WhatIfCase) -> tuple[UUID, list[Any]]:
    """The case's question in a What if thread of its own, on its recorded cassette: the thread
    and the stream's parts, which end in a finished answer (an error part names its code)."""
    body = {"message": case.question, "locale": case.locale.value, "agent": "what_if"}
    async with what_if_cases.client(
        SETTINGS, "replay", CASSETTES_DIR / f"{case.name}.json.gz"
    ) as llm:
        parts = await story.chat(body, llm)
    check_sequence(parts)
    assert parts[-1].type == "finish", parts[-1]
    assert isinstance(parts[-2], AnswerPart)
    thread_id: UUID = parts[1].data.thread_id
    return thread_id, parts


def _answer(parts: list[Any]) -> ChatAnswer:
    answer: ChatAnswer = parts[-2].data
    return answer


def _tools(parts: list[Any]) -> list[str]:
    return [p.data.name for p in parts if p.type == "data-tool"]


def _check_as_recorded(case: WhatIfCase, parts: list[Any]) -> dict[str, Any]:
    """The answer shows what the recording kept: its tool calls, and each shown claim's kind and
    slots in order; no sentence holds a digit. The case's recorded outcome."""
    recorded = RECORDED[case.name]
    assert isinstance(recorded, dict)
    answer = _answer(parts)
    assert _tools(parts) == [t.split(":")[0] for t in recorded["tools"]], case.name
    claims = [claim.model_dump(mode="json") for claim in answer.claims]
    shown = [
        {"kind": c["kind"], "slots": [p["slot"] for p in c["parts"] if p["type"] == "slot"]}
        for c in claims
    ]
    if recorded["kind"] == "answer":
        assert shown == recorded["shown"], case.name
        assert answer.removed_claims == recorded["removed"], case.name
    sentences = [p["text"] for c in claims for p in c["parts"] if p["type"] == "text"]
    for estimate in answer.estimates:
        sentences += [run.text for run in (*estimate.subject, *estimate.assumptions)]
    assert not any(ch.isdigit() for sentence in sentences for ch in sentence), case.name
    return recorded


async def _takes_a_job(story: Story) -> UUID:
    """The engine's simulation of the job: the preview's month by month on its inputs, which are
    the recorded ones the form opens with; the thread listed by its agent."""
    case = WHAT_IF["aleksi-takes-a-job"]
    thread_id, parts = await _ask(story, case)
    recorded = _check_as_recorded(case, parts)
    answer = _answer(parts)
    assert answer.kind.value == "answer" and answer.estimates == []
    (simulation,) = answer.simulations
    shown = simulation.model_dump(mode="json")
    assert shown["kind"] == "catalog" and shown["type"] == "take_job"
    (recorded_simulation,) = recorded["simulations"]
    assert shown["inputs"] == recorded_simulation["inputs"]
    # Every amount the claims show is the simulation's, by its handle. A case claim (v5) holds no
    # slot, so no amount, and cites the file's facts.
    assert any(claim.kind.value == "calculation" for claim in answer.claims)
    for claim in answer.claims:
        if claim.kind.value == "case":
            assert not any(p.type == "slot" for p in claim.parts)
            assert {c.type for c in claim.citations} == {"object"}
            continue
        assert [c.type for c in claim.citations] == ["calculation"]
        assert claim.citations[0].result_id == simulation.id
    preview = await story.post(
        "/v1/scenarios/preview", {"type": shown["type"], "inputs": shown["inputs"]}
    )
    assert shown["result"] == preview.json()
    assert shown["result"]["months"], shown["result"]

    listed = await story.get("/v1/chat/threads", agent="what_if")
    assert [t["id"] for t in listed["threads"]] == [str(thread_id)]
    assert listed["threads"][0]["agent"] == "what_if"
    detail = await story.get(f"/v1/chat/threads/{thread_id}")
    assert (detail["agent"], detail["context_object"]) == ("what_if", None)
    question, reply = detail["messages"]
    assert (question["role"], question["text"]) == ("user", case.question)
    assert (reply["role"], reply["status"]) == ("assistant", "complete")
    assert reply["answer"] == answer.model_dump(mode="json")
    return thread_id


async def _job_and_move(story: Story) -> UUID:
    """A job and a move together: one free-form simulation through `simulate_changes`."""
    case = WHAT_IF["aleksi-job-and-move"]
    thread_id, parts = await _ask(story, case)
    recorded = _check_as_recorded(case, parts)
    # The engine through free-form changes alone; the place's number looked up (11.10a).
    scenario_tools = {"preview_scenario", "simulate_changes"}
    assert [name for name in _tools(parts) if name in scenario_tools] == ["simulate_changes"]
    assert "find_municipality" in _tools(parts)
    answer = _answer(parts)
    (simulation,) = answer.simulations
    shown = simulation.model_dump(mode="json")
    assert shown["kind"] == "changes" and shown["result"] is not None
    (recorded_simulation,) = recorded["simulations"]
    assert recorded_simulation["kind"] == "changes"
    return thread_id


async def _subtenant(story: Story) -> UUID:
    """An amount no engine computes: the AI estimate shown with its provenance, as recorded."""
    case = WHAT_IF["aleksi-subtenant"]
    thread_id, parts = await _ask(story, case)
    recorded = _check_as_recorded(case, parts)
    answer = _answer(parts)
    assert answer.simulations == []
    (estimate,) = answer.estimates
    shown = estimate.model_dump(mode="json")
    (recorded_estimate,) = recorded["estimates_shown"]
    assert shown["unit"] == recorded_estimate["unit"]
    assert shown["amount"]["value"]["cents"] == recorded_estimate["cents"]
    assert shown["amount"]["provenance"] == "ai_estimate"
    assert shown["inputs"] and shown["steps"]
    slots = [
        p
        for claim in answer.claims
        for p in claim.model_dump(mode="json")["parts"]
        if p["type"] == "slot"
    ]
    assert slots and all(s["ref"] == shown["id"] for s in slots)
    assert all(s["provenance"] == "ai_estimate" for s in slots)
    return thread_id


async def _tax_on_pay(story: Story) -> UUID:
    """Out of scope: the referral alone, no tool called and no model-written claim."""
    case = WHAT_IF["aleksi-tax-on-pay"]
    thread_id, parts = await _ask(story, case)
    recorded = _check_as_recorded(case, parts)
    answer = _answer(parts)
    assert answer.kind.value == "referral" and answer.referral is not None
    assert answer.referral.code == recorded["referral"] == "tax"
    assert (answer.claims, answer.simulations, answer.estimates) == ([], [], [])
    return thread_id


# --- the threads, the decision chat and the export -----------------------------------------------


async def _threads(story: Story, threads: set[UUID]) -> None:
    """Each What if thread listed by its agent, with its question and answer."""
    listed = (await story.get("/v1/chat/threads", agent="what_if"))["threads"]
    assert {UUID(t["id"]) for t in listed} == threads
    assert all((t["agent"], t["message_count"]) == ("what_if", 2) for t in listed)
    assert (await story.get("/v1/chat/threads", agent="chat"))["threads"] == []


async def _decision_chat(story: Story, services: CommandServices, user_id: UUID) -> UUID:
    """The same file's decision chat still answers, with its verified claims, in a chat thread."""
    context = await context_ref(services, user_id, DECISION_CHAT)
    assert context is not None
    llm = chat_cases.replay_client(SETTINGS, DECISION_CHAT.name)
    try:
        parts = await story.chat(chat_body(DECISION_CHAT, context), llm)
    finally:
        await llm.aclose()
    check_sequence(parts)
    assert parts[-1].type == "finish", parts[-1]
    answer = _answer(parts)
    assert answer.kind.value == "answer" and answer.claims
    assert answer.simulations == [] and answer.estimates == []
    for citation in (c for claim in answer.claims for c in claim.citations):
        if citation.type == "section_version":
            assert citation.citation_id is not None, answer.claims
    thread_id: UUID = parts[1].data.thread_id
    (listed,) = (await story.get("/v1/chat/threads", agent="chat"))["threads"]
    assert listed["id"] == str(thread_id)
    assert listed["context_object"] == {"type": context.type.value, "id": str(context.id)}
    return thread_id


async def _export(story: Story, what_if: set[UUID], decision_thread: UUID) -> None:
    """The export bundle, schema 8, holds every message with its agent, and the What if answers
    with their simulations and estimate."""
    exported = (await story.post("/v1/commands/export_case_file", {})).json()
    bundle = exported["bundle"]
    assert bundle["schema_version"] == "8"
    messages = bundle["objects"]["chat_messages"]
    agents = {UUID(m["thread_id"]): m["agent"] for m in messages}
    assert agents == {**dict.fromkeys(what_if, "what_if"), decision_thread: "chat"}
    answers = [
        m["content"]
        for m in messages
        if m["agent"] == "what_if" and m["role"] == "assistant" and m["status"] == "complete"
    ]
    assert len(answers) == len(what_if)
    simulations = [s["kind"] for a in answers for s in a.get("simulations", [])]
    assert sorted(simulations) == ["catalog", "changes"]
    (estimate,) = [e for a in answers for e in a.get("estimates", [])]
    recorded = RECORDED["aleksi-subtenant"]
    assert isinstance(recorded, dict)
    assert [estimate["amount"]["cents"]] == [e["cents"] for e in recorded["estimates_shown"]]
