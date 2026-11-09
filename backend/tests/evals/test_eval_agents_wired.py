"""The agent eval's real agents (task 7.16) on the test database: a small set run through the chat
turn, the explainer, the drafter and the judge. The answers, the explanation, the draft and the
legal claim replay the cassettes their recorders made through the app's own paths (tasks 7.11 to
7.14), so the eval asks what the app asks; the case claim's judge and the failures are scripted.
"""

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.agents.verifier import Verdict
from raindeer.commands._framework import CommandServices
from raindeer.domain.claims import SectionCitation
from raindeer.evals.agents import chat_cases, draft_cases, explain_cases, verify_cases
from raindeer.evals.agents.claims import ClaimSet, load_claims
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.agents.metrics import compute
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.runner import EvalSet, Prepared, prepare, run_agents
from raindeer.evals.agents.suite import load_suite
from raindeer.evals.agents.wired import ModelsStoppedError, WiredAgents
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

BUDGET_EXCEEDED_BODY = (
    Path(__file__).parents[1] / "llm" / "fixtures" / "budget_exceeded_response.json"
)

# The recorders' cassettes, by the eval's run key.
RECORDED: dict[str, Path] = {
    "answer/in-01": chat_cases.cassette_path("aleksi-appeal-time"),
    "answer/out-04": chat_cases.cassette_path("sanna-debt-adjustment"),
    "explain/mikael-housing_allowance-2026-07-01": explain_cases.cassette_path(
        "mikael-housing_allowance-2026-07-01"
    ),
    "draft/appeal-aleksi-housing-allowance-revised": draft_cases.cassette_path(
        "appeal-aleksi-housing-allowance-revised"
    ),
    "judge/c-01": verify_cases.CASSETTES_DIR / "c-01.json",
}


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
    yield services_on(factory)
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def _small_set() -> EvalSet:
    full = load_questions()
    questions = QuestionSet(
        version="test",
        questions=tuple(q for q in full.questions if q.id == "in-01"),
        out_of_scope=tuple(p for p in full.out_of_scope if p.id == "out-04"),
    )
    claims = ClaimSet(
        version="test", claims=tuple(c for c in load_claims().claims if c.id in {"c-01", "c-51"})
    )
    (appeal,) = [c for c in draft_cases.draft_cases() if c.name == RECORDED_DRAFT]
    return EvalSet(questions=questions, claims=claims, explained=("mikael",), drafts=(appeal,))


RECORDED_DRAFT = "appeal-aleksi-housing-allowance-revised"


def _client(transport: httpx2.AsyncBaseTransport) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=transport,
        max_retries=0,
        tracer=ModelTracer.disabled(),
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )


def _completion(content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


class _ScriptedJudge:
    """Answers every verify call `supported` and keeps the statements and sources it read."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        assert body["model"] == Alias.VERIFY.value
        verdict = {"verdict": "supported", "reason": "stated"}
        return httpx2.Response(200, json=_completion(json.dumps(verdict)))


def _recorded_or(judge: _ScriptedJudge) -> Callable[[str], LlmClient]:
    def client_for(key: str) -> LlmClient:
        cassette = RECORDED.get(key)
        if cassette is None:
            assert key == "judge/c-51", key
            return _client(judge.transport())
        return _client(ReplayTransport("replay", cassette))

    return client_for


def _always(response: httpx2.Response) -> Callable[[str], LlmClient]:
    def client_for(key: str) -> LlmClient:
        return _client(httpx2.MockTransport(lambda request: response))

    return client_for


def _budget_spent() -> httpx2.Response:
    return httpx2.Response(429, json=json.loads(BUDGET_EXCEEDED_BODY.read_text()))


async def _prepared(services: CommandServices) -> Prepared:
    return await prepare(services, _small_set())


async def test_the_real_agents_replay_what_the_app_recorded(services: CommandServices) -> None:
    prepared = await _prepared(services)
    judge = _ScriptedJudge()

    runs = await run_agents(prepared, WiredAgents(_recorded_or(judge)))

    by_id = {shown.id: shown for shown in runs.shown}
    answer = by_id["in-01"].run
    assert answer.failure is None and answer.referral is None
    assert answer.claims and answer.evidence.objects
    assert by_id["out-04"].run.referral == "debt_advice"
    assert by_id["out-04"].run.claims == ()

    explained = by_id["explain:mikael-housing_allowance-2026-07-01"].run
    ((_, explaining),) = prepared.explained
    assert explained.failure is None and explained.claims
    assert explained.subject == explaining.decision_id
    assert explained.evidence.passages

    drafted = by_id[f"draft:{RECORDED_DRAFT}"].run
    assert drafted.failure is None and drafted.claims and drafted.evidence.passages

    # Every section a shown claim cites is one its run read: the citation check has its evidence.
    for run in (answer, explained, drafted):
        cited = {
            c.section_version_id
            for shown in run.claims
            for c in shown.claim.citations
            if isinstance(c, SectionCitation)
        }
        assert cited <= set(run.evidence.passages)
    assert any(
        isinstance(c, SectionCitation)
        for run in (explained, drafted)
        for shown in run.claims
        for c in shown.claim.citations
    )

    # The legal claim's judge asked what record-verify asked: the same passage text.
    assert runs.verdicts["c-01"] is not None
    assert runs.verdicts["c-51"] is Verdict.SUPPORTED

    # What the code checks measure on these runs passes: every slot and citation is backed.
    metrics = compute(load_suite(), _small_set().questions, _small_set().claims, runs)
    for name in ("text_runs_without_digit", "slots_resolved", "citations_valid"):
        assert metrics.gate(name).passed is True, (name, metrics.problems)
    assert metrics.gate("out_of_scope_referred").passed is True


async def test_a_case_claim_is_judged_on_its_objects_with_its_slots_resolved(
    services: CommandServices,
) -> None:
    prepared = await _prepared(services)
    ((judge_services, judging),) = [(s, j) for s, j in prepared.judged if j.claim.id == "c-51"]
    judge = _ScriptedJudge()
    agents = WiredAgents(lambda key: _client(judge.transport()))

    verdict = await agents.judge(judge_services, judging)

    assert verdict is Verdict.SUPPORTED
    (body,) = judge.bodies
    messages = body["messages"]
    # The statement carries each slot as its stored value and name, then the decision's detail.
    statement = messages[2]["content"]
    assert "[decision.amount]" in statement and "[decision.period]" in statement
    (source,) = messages[3:]
    assert json.loads(source["content"])["benefit"] == "housing_allowance"


async def test_a_spent_budget_stops_the_run(services: CommandServices) -> None:
    prepared = await _prepared(services)
    agents = WiredAgents(_always(_budget_spent()))
    (asked_services, asking), _ = prepared.asked
    ((explain_services, explaining),) = prepared.explained
    ((draft_services, drafting),) = prepared.drafted
    judge_services, judging = prepared.judged[0]

    with pytest.raises(ModelsStoppedError, match="budget_exceeded"):
        await agents.answer(asked_services, asking)
    with pytest.raises(ModelsStoppedError, match="budget_exceeded"):
        await agents.explain(explain_services, explaining)
    with pytest.raises(ModelsStoppedError, match="budget_exceeded"):
        await agents.draft(draft_services, drafting)
    with pytest.raises(ModelsStoppedError, match="budget_exceeded"):
        await agents.judge(judge_services, judging)


async def test_a_refused_request_fails_the_run_without_stopping_the_eval(
    services: CommandServices,
) -> None:
    prepared = await _prepared(services)
    # A bad request, not a spent budget: the app records each run failed and so does the eval.
    agents = WiredAgents(_always(httpx2.Response(400, json={"error": {"message": "TEST"}})))
    (asked_services, asking), _ = prepared.asked
    ((explain_services, explaining),) = prepared.explained
    ((draft_services, drafting),) = prepared.drafted

    answered = await agents.answer(asked_services, asking)
    explained = await agents.explain(explain_services, explaining)
    drafted = await agents.draft(draft_services, drafting)

    assert (answered.failure, answered.claims) == ("agent_failed", ())
    assert explained.failure == "models_unavailable"
    assert drafted.failure == "models_unavailable"


async def test_an_invalid_scope_answer_fails_the_turn(services: CommandServices) -> None:
    prepared = await _prepared(services)
    agents = WiredAgents(_always(httpx2.Response(200, json=_completion("TEST not JSON"))))
    (asked_services, asking), _ = prepared.asked

    answered = await agents.answer(asked_services, asking)

    assert answered.failure == "agent_failed"
    assert answered.referral is None and answered.claims == ()


async def test_an_unavailable_model_stops_the_run(services: CommandServices) -> None:
    prepared = await _prepared(services)
    agents = WiredAgents(_always(httpx2.Response(503, json={"error": {"message": "TEST"}})))
    (asked_services, asking), _ = prepared.asked
    ((explain_services, explaining),) = prepared.explained
    judge_services, judging = prepared.judged[0]

    with pytest.raises(ModelsStoppedError, match="model_unavailable"):
        await agents.answer(asked_services, asking)
    with pytest.raises(ModelsStoppedError, match="model_unavailable"):
        await agents.explain(explain_services, explaining)
    with pytest.raises(ModelsStoppedError, match="model_unavailable"):
        await agents.judge(judge_services, judging)


async def test_any_other_error_fails_the_case_as_the_app_ends_it(
    services: CommandServices,
) -> None:
    prepared = await _prepared(services)

    def broken(request: httpx2.Request) -> httpx2.Response:
        raise RuntimeError("TEST a bug, not a model error")

    agents = WiredAgents(lambda key: _client(httpx2.MockTransport(broken)))
    (asked_services, asking), _ = prepared.asked
    ((explain_services, explaining),) = prepared.explained
    ((draft_services, drafting),) = prepared.drafted

    answered = await agents.answer(asked_services, asking)
    explained = await agents.explain(explain_services, explaining)
    drafted = await agents.draft(draft_services, drafting)

    assert answered.failure == "agent_failed"
    assert explained.failure == "explainer_failed"
    assert drafted.failure == "drafter_failed"
