"""The What if eval's runner (task 11.8) on the test database with a scripted gateway: each case
seeded and asked as 11.6's turns are, an engine case's expected result read from the seeded case
file, each turn's calls counted, and the metrics reading the runs. A case file the seeded file
doesn't give is refused, and a spent budget stops the run."""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.commands._framework import CommandServices
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.evals.what_if.chat_cases import case_rows, seed_reviewed_parameters
from raindeer.evals.what_if.metrics import compute
from raindeer.evals.what_if.outcomes import outcomes_of
from raindeer.evals.what_if.questions import CatalogCase, ReferralCase, load_questions
from raindeer.evals.what_if.runner import ModelsStoppedError, SetMismatchError, run_cases
from raindeer.evals.what_if.suite import load_suite
from raindeer.evals.what_if.written import CaseTally
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient

BY_ID = {case.id: case for case in load_questions().cases}

type Step = Callable[[list[dict[str, Any]]], dict[str, Any]]


def _completion(content: str | None, calls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {"index": 0, "message": message, "finish_reason": "tool_calls" if calls else "stop"}
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
    }


def _handle(messages: list[dict[str, Any]]) -> str:
    """The handle of the one simulation the loop's tools returned."""
    (found,) = [
        json.loads(m["content"])["simulation"]
        for m in messages
        if m["role"] == "tool" and "simulation" in json.loads(m["content"])
    ]
    handle: str = found
    return handle


def _preview(case: CatalogCase) -> list[Step]:
    """The expected preview, a prose answer, then one calculation claim on the simulation."""
    inputs = {
        name: value.isoformat() if hasattr(value, "isoformat") else value
        for name, value in case.expected.inputs.items()
    }
    call = {
        "id": "call_a",
        "type": "function",
        "function": {
            "name": "preview_scenario",
            "arguments": json.dumps({"type": case.expected.type.value, "inputs": inputs}),
        },
    }

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        handle = _handle(messages)
        claim = {
            "kind": "calculation",
            "parts": [
                {"type": "text", "text": "TEST The difference in the second month is "},
                {"type": "slot", "slot": "simulation.m2.total_difference", "ref": handle},
            ],
            "cites": [handle],
        }
        return _completion(json.dumps({"claims": [claim], "estimates": []}))

    return [lambda _: _completion(None, [call]), lambda _: _completion("TEST An answer."), written]


@dataclass
class Gateway:
    """The scope check answers `routes` by case; the scenario alias plays the case's steps; every
    judge supports. `status` answers every call with that status instead."""

    steps: dict[str, list[Step]]
    routes: dict[str, str | None]
    case: str = ""
    status: int = 200
    calls: list[str] = field(default_factory=list)

    def client_for(self, case_id: str, tally: CaseTally) -> LlmClient:
        self.case = case_id
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=tally.transport(httpx2.MockTransport(self._answer)),
            max_retries=0,
            external_aliases=DEFAULT_EXTERNAL_ALIASES,
        )

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.calls.append(f"{self.case}:{body['model']}")
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"type": "budget_exceeded"}})
        if body["model"] == Alias.SMALL.value:
            referral = self.routes[self.case]
            route = {"in_scope": referral is None, "referral": referral}
            return httpx2.Response(200, json=_completion(json.dumps(route)))
        if body["model"] == Alias.VERIFY.value:
            verdict = {"verdict": "supported", "reason": "stated"}
            return httpx2.Response(200, json=_completion(json.dumps(verdict)))
        step = self.steps[self.case].pop(0)
        return httpx2.Response(200, json=step(body["messages"]))


@pytest.fixture
async def services(db_connection: AsyncConnection) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        class_=AsyncSession,
    )
    corpus_llm = corpus_client(replay_settings())
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    await seed_reviewed_parameters(factory)
    yield services_on(factory)
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_each_case_is_asked_on_its_seeded_file_and_scored(
    services: CommandServices,
) -> None:
    catalog = BY_ID["cat-01"]
    referral = BY_ID["out-01"]
    assert isinstance(catalog, CatalogCase) and isinstance(referral, ReferralCase)
    gateway = Gateway(
        steps={"cat-01": _preview(catalog)},
        routes={"cat-01": None, "out-01": referral.referral},
    )
    ended: list[str] = []

    runs = await run_cases(
        services, [catalog, referral], gateway.client_for, lambda run: ended.append(run.case.id)
    )

    assert ended == ["cat-01", "out-01"]
    metrics = compute(load_suite(), runs)
    assert not metrics.failed and metrics.problems == ()
    figures = {c.id: c for c in metrics.cases}
    assert figures["cat-01"].engine_match is True and figures["cat-01"].claims_shown == 1
    assert figures["out-01"].referral_right is True
    # small, three scenario calls and one judge; then the referral's small alone.
    assert runs[0].usage.as_json() == {
        "raindeer-scenario": {"calls": 3, "prompt_tokens": 300, "completion_tokens": 30},
        "raindeer-small": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 10},
        "raindeer-verify": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 10},
    }
    assert runs[1].usage.as_json() == {
        "raindeer-small": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 10}
    }
    outcomes = outcomes_of(runs)["cases"]
    assert outcomes["out-01"]["turn"] == {"kind": "referral", "referral": "tax", "tools": []}
    assert outcomes["cat-01"]["turn"]["tools"] == ["preview_scenario"]


async def test_a_case_file_the_seeded_file_doesnt_give_is_refused(
    services: CommandServices,
) -> None:
    catalog = BY_ID["cat-01"]
    assert isinstance(catalog, CatalogCase)
    other = ("1.00", *catalog.expected.differences[1:])
    wrong = catalog.model_copy(
        update={"expected": catalog.expected.model_copy(update={"differences": other})}
    )
    gateway = Gateway(steps={"cat-01": _preview(catalog)}, routes={"cat-01": None})

    with pytest.raises(SetMismatchError, match="cat-01: the seeded case file gives"):
        await run_cases(services, [wrong], gateway.client_for)

    # Checked before the turn: no model was asked.
    assert gateway.calls == []


async def test_a_spent_budget_stops_the_run(services: CommandServices) -> None:
    referral = BY_ID["out-01"]
    gateway = Gateway(steps={}, routes={"out-01": "tax"}, status=429)

    with pytest.raises(ModelsStoppedError) as stopped:
        await run_cases(services, [referral, BY_ID["out-02"]], gateway.client_for)

    assert stopped.value.key == "out-01"
    assert all(call.startswith("out-01:") for call in gateway.calls)


async def test_the_case_files_rows_are_compared_by_content_not_count(
    services: CommandServices,
) -> None:
    persona = load_persona("aleksi")
    user_id = await seed_persona(services, persona, "TEST-what-if-rows")
    before = await case_rows(services, user_id)
    async with services.session_factory() as session, session.begin():
        await session.execute(
            text(
                "UPDATE facts SET valid_to = DATE '2030-01-01' "
                "WHERE user_id = :user_id AND key = 'housing.type'"
            ),
            {"user_id": user_id},
        )

    after = await case_rows(services, user_id)

    assert after["facts"] != before["facts"]
    assert after["facts"].split(",")[0] == before["facts"].split(",")[0]
    assert {k: v for k, v in after.items() if k != "facts"} == {
        k: v for k, v in before.items() if k != "facts"
    }
