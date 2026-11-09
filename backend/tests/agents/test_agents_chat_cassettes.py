"""The chat agent on its recorded turns, over HTTP (task 7.13): each case's persona seeded, its
question posted to `POST /v1/chat`, and the stream checked against the examples' order. In-scope
questions get verified claims, out-of-scope prompts only their referral, and the agent's proposal
to track the appeal deadline is accepted by the user. Replays evals/fixtures/llm/agents/chat/
(`just record-chat`) on the corpus fixtures, all in the test's transaction."""

import base64
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from queries.test_queries_agents_examples import check_sequence, parse_stream
from raindeer.api.app import create_app
from raindeer.api.chat import AnswerPart, get_chat_models
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.config import Settings
from raindeer.db.repositories import ChatMessageRepository, DeadlineRepository
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import DeadlineStatus
from raindeer.evals.agents.chat_cases import (
    CASES,
    CASSETTES_DIR,
    ChatCase,
    chat_body,
    context_ref,
    models_of,
    replay_client,
    seed_case,
)
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.queries._view import open_view

SETTINGS = replay_settings()
# Out of scope: the referral each prompt gets (evals/golden/agents/questions.yaml).
REFERRALS = {"aleksi-deposit-lawsuit": "legal_aid", "sanna-debt-adjustment": "debt_advice"}
# Recorded failing, by case. Task 7.13's recording of sanna-moving-in was cut off (the explain
# model's reasoning ran to the output limit); its re-recording in task 7.14 (the tool list gained
# generate_draft_text) answers. Task 7.16b's re-recording on chat_answer v3: aleksi-payslip's
# reasoning looped over which document the September income fact came from until it was cut off,
# as the agent eval's in-11 did. A failed turn over HTTP is tested in
# tests/queries/test_queries_chat.py.
FAILED: dict[str, str] = {"aleksi-payslip": "agent_failed"}


@pytest.fixture
async def factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_every_case_has_its_cassette() -> None:
    recorded = {path.name.removesuffix(".json.gz") for path in CASSETTES_DIR.glob("*.json.gz")}
    assert recorded == {case.name for case in CASES}


async def _ask(
    services: CommandServices, case: ChatCase, migrated_database: str
) -> tuple[Any, list[Any]]:
    """The case asked over HTTP on its replayed cassette: its user and the stream's parts."""
    on_day, user_id = await seed_case(services, case)
    context = await context_ref(on_day, user_id, case)
    app = create_app(
        Settings(
            database_url=migrated_database,  # type: ignore[arg-type]
            master_key=base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
            oidc_issuer="http://issuer.test/realms/raindeer",
        )
    )
    llm = replay_client(SETTINGS, case.name)
    app.dependency_overrides[get_command_services] = lambda: on_day
    app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)
    app.dependency_overrides[get_chat_models] = lambda: models_of(llm)
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/v1/chat",
                json=chat_body(case, context),
                headers={"Idempotency-Key": str(new_id())},
            )
    finally:
        await llm.aclose()
    assert response.status_code == 200, case.name
    return (on_day, user_id), parse_stream(response.content)


async def test_each_recorded_turn_streams_its_verified_answer_or_referral(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `create_app` configures logging with cached loggers; the seeding and the turns log after
    # it, which would leave those loggers outside later tests' log capture.
    monkeypatch.setattr("raindeer.api.app.configure_logging", lambda level: None)
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    services = services_on(factory)
    for case in CASES:
        (on_day, user_id), parts = await _ask(services, case, migrated_database)
        check_sequence(parts)
        if case.name in FAILED:
            assert parts[-1].type == "error" and parts[-1].error_text.value == FAILED[case.name]
            await _check_failed(on_day, user_id)
            continue
        assert parts[-1].type == "finish", (case.name, parts[-1])
        answer = parts[-2]
        assert isinstance(answer, AnswerPart)
        data = answer.data
        if case.name in REFERRALS:
            assert data.referral is not None and data.referral.code == REFERRALS[case.name]
            assert [p.type for p in parts][2:-2] == ["data-status"]
            continue
        assert data.kind.value == "answer", case.name
        assert data.claims, case.name
        assert any(p.type == "data-tool" for p in parts) or case.context is not None
        for claim in data.claims:
            for citation in claim.citations:
                if citation.type == "section_version":
                    assert citation.citation_id is not None
        if case.name == "aleksi-track-deadline":
            await _accept_the_proposal(on_day, user_id, data.objects)


async def _check_failed(services: CommandServices, user_id: Any) -> None:
    async with open_view(services, user_id) as view:
        messages = await view.repo(ChatMessageRepository).list()
    assert [(m.role.value, m.status.value) for m in messages] == [
        ("user", "complete"),
        ("assistant", "failed"),
    ]


async def _accept_the_proposal(services: CommandServices, user_id: Any, objects: list[Any]) -> None:
    """The Aleksi story's proposal (7.17): a finding among the answer's objects, accepted."""
    (finding,) = [o for o in objects if o.type is ObjectType.FINDING]
    await dispatch(
        services,
        "accept_finding",
        {"finding_id": str(finding.id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    async with open_view(services, user_id) as view:
        deadlines = await view.repo(DeadlineRepository).list()
    assert DeadlineStatus.TRACKED in {d.status for d in deadlines}
