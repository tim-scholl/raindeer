"""The What if assistant on its recorded turns (task 11.6): each case's persona seeded, its question
asked in a What if thread and the turn replayed from evals/fixtures/llm/what_if/chat/
(`just record-what-if`) on the corpus fixtures and the reviewed parameters, all in the test's
transaction. Each turn's outcome is the one recorded in `outcomes.json`; a catalog type's
simulation is the preview on its inputs, month by month; the combined change went through
`simulate_changes`; the referral holds no model-written claim; no sentence holds a digit; and a
turn writes nothing but its chat message."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.commands._framework import CommandServices
from raindeer.commands._scenarios import ScenarioRequest
from raindeer.db.repositories import ChatMessageRepository
from raindeer.domain.chat import ChatAgent, ChatAnswerContent
from raindeer.domain.claims import ClaimKind, TextRun
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import load_persona
from raindeer.evals.what_if.chat_cases import (
    CASES,
    CASSETTES_DIR,
    OUTCOMES_FILE,
    AskedCase,
    CaseKind,
    ask_case,
    client,
    models_of,
    outcome_data,
    read_outcomes,
    seed_reviewed_parameters,
)
from raindeer.queries._view import open_view
from raindeer.queries.chat import CatalogSimulationView, answer_view
from raindeer.queries.scenarios import preview_scenario

SETTINGS = replay_settings()


@pytest.fixture
async def factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_every_case_has_its_cassette_and_outcome() -> None:
    recorded = {path.name.removesuffix(".json.gz") for path in CASSETTES_DIR.glob("*.json.gz")}
    assert recorded == {case.name for case in CASES}
    assert OUTCOMES_FILE.is_file() and set(read_outcomes()) == recorded


def test_the_cases_are_those_the_task_names() -> None:
    kinds = [case.kind for case in CASES]
    assert kinds.count(CaseKind.CATALOG) == 4
    assert {CaseKind.COMBINED, CaseKind.ESTIMATE, CaseKind.REFERRAL} <= set(kinds)
    assert any(case.locale.value == "fi" for case in CASES)


async def test_each_recorded_turn_replays_as_recorded(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    await seed_reviewed_parameters(factory)
    services = services_on(factory)
    recorded = read_outcomes()
    types: set[str] = set()
    for case in CASES:
        async with client(SETTINGS, "replay", CASSETTES_DIR / f"{case.name}.json.gz") as llm:
            asked = await ask_case(services, case, models_of(llm))
        assert outcome_data(asked.recorded) == recorded[case.name], case.name
        # A turn writes its chat message and nothing else (ADR-0033).
        assert asked.rows_after == asked.rows_before, case.name
        content = await _stored(services, asked)
        _check_no_digit(content)
        match case.kind:
            case CaseKind.CATALOG:
                types |= await _check_catalog(services, asked, content)
            case CaseKind.COMBINED:
                assert "simulate_changes" in [c.name for c in asked.recorded.tool_calls]
                assert all(isinstance(s, ChangesSimulation) for s in content.simulations)
            case CaseKind.REFERRAL:
                assert content.referral is not None and content.claims == ()
                assert content.removed_claims == 0 and asked.recorded.tool_calls == ()
            case CaseKind.ESTIMATE:
                _check_estimate(asked, content)
    # Each catalog type answered with its simulation (the recording's outcome, pinned above).
    assert types == {"take_job", "job_ends", "move_or_rent_change", "household_change"}


async def _stored(services: CommandServices, asked: AskedCase) -> ChatAnswerContent:
    async with open_view(services, asked.user_id) as view:
        stored = await view.repo(ChatMessageRepository).get(asked.turn.message_id)
    assert stored is not None and stored.agent is ChatAgent.WHAT_IF
    assert stored.status is ChatMessageStatus.COMPLETE, asked.case.name
    assert isinstance(stored.content, ChatAnswerContent)
    return stored.content


def _check_no_digit(content: ChatAnswerContent) -> None:
    texts = [p.text for s in content.claims for p in s.claim.parts if isinstance(p, TextRun)]
    for estimate in content.estimates:
        texts += [run.text for run in (*estimate.subject, *estimate.assumptions)]
    assert not any(ch.isdigit() for t in texts for ch in t)


async def _check_catalog(
    services: CommandServices, asked: AskedCase, content: ChatAnswerContent
) -> set[str]:
    """Each catalog simulation the answer holds is the preview on its inputs, on the turn's
    day; the types it answered with."""
    on_day = _on_day(services, asked)
    found: set[str] = set()
    async with open_view(on_day, asked.user_id) as view:
        shown = await answer_view(view, content)
        for simulation, view_ in zip(content.simulations, shown.simulations, strict=True):
            if not isinstance(simulation, CatalogSimulation):
                continue
            assert isinstance(view_, CatalogSimulationView)
            request = ScenarioRequest.model_validate(
                {"type": simulation.type.value, "inputs": simulation.inputs}
            )
            assert view_.result == await preview_scenario(view, request), asked.case.name
            found.add(simulation.type.value)
    return found


def _on_day(services: CommandServices, asked: AskedCase) -> CommandServices:
    return on_seeding_day(services, load_persona(asked.case.persona))


def _check_estimate(asked: AskedCase, content: ChatAnswerContent) -> None:
    """An estimate is shown only when it passed its checks and two of three judges; a claim on
    one is a calculation claim showing an AI estimate."""
    outcomes = asked.recorded.estimate_outcomes
    assert len(content.estimates) == sum(o.kept for o in outcomes)
    for shown in content.claims:
        if shown.claim.kind is ClaimKind.CALCULATION:
            held = {e.id for e in content.estimates}
            for slot in shown.slots:
                assert (slot.ref in held) == (slot.provenance is ProvenanceKind.AI_ESTIMATE)
