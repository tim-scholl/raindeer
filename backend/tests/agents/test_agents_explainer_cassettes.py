"""The explainer on its recorded runs (task 7.12): every golden Kela decision of the seeded
personas gets a `ready` explanation with a headline and a verified citation of its legal basis,
cited as of its period's start; a second request reuses it. Replays
evals/fixtures/llm/agents/explain/ (`just record-explain`) on the corpus fixtures, all in the
test's transaction."""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.agents.explainer import legal_basis_sections
from raindeer.commands._framework import Actor, InMemoryJobQueue, dispatch
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import SectionCitation
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import CitationStatus, ExplanationStatus
from raindeer.evals.agents.explain_cases import (
    CASSETTES_DIR,
    PERSONAS,
    ExplainedCase,
    corpus_client,
    explain_persona,
    replay_client,
    replay_settings,
    services_on,
)
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import load_persona
from raindeer.llm.aliases import Alias

SETTINGS = replay_settings()
# The decisions in force of the seeded personas, each with its period's start (ADR-0024).
EXPECTED = {
    "aleksi-yleistuki-2026-05-01": date(2026, 5, 1),
    "aleksi-housing_allowance-2026-08-01": date(2026, 8, 1),
    "aleksi-housing_allowance-2026-09-01": date(2026, 9, 1),
    "jari-toimeentulotuki-2026-10-01": date(2026, 10, 1),
    "mikael-housing_allowance-2026-07-01": date(2026, 7, 1),
    "sanna-housing_allowance-2026-09-01": date(2026, 9, 1),
}
# The one letter whose legal basis no section resolves (the parser leaves "Laki yleistuesta"
# unresolved, task 5.8): cited through the search fallback, from the benefit's act (owner,
# 2026-11-05, task 7.12 plan).
FALLBACK = {"aleksi-yleistuki-2026-05-01": "48/2026"}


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
    assert recorded == set(EXPECTED)


async def test_each_golden_kela_decision_is_explained_with_a_verified_legal_citation(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    services = services_on(factory)
    cases: list[ExplainedCase] = []
    for name in PERSONAS:
        cases += await explain_persona(
            services, load_persona(name), lambda case: replay_client(SETTINGS, case)
        )

    assert {case.name: case.explanation.as_of for case in cases} == EXPECTED
    for case in cases:
        await _check(factory, case)
    # The Swedish letter is explained in Swedish, citing the Swedish wording.
    (mikael,) = [case for case in cases if case.persona.persona == "mikael"]
    assert mikael.explanation.locale is Locale.SV

    # A second request reuses the ready explanation and queues nothing.
    first = cases[0]
    jobs = services.jobs
    assert isinstance(jobs, InMemoryJobQueue)
    queued = len(jobs.jobs)
    result = await dispatch(
        services,
        "request_explanation",
        {"decision_id": str(first.decision.id), "locale": first.persona.locale.value},
        actor=Actor.user(first.decision.user_id),
        user_id=first.decision.user_id,
        idempotency_key=new_id(),
    )
    assert [ref.id for ref in result.objects] == [first.explanation.id]
    assert len(jobs.jobs) == queued


async def _check(factory: async_sessionmaker[AsyncSession], case: ExplainedCase) -> None:
    explanation = case.explanation
    assert explanation.status is ExplanationStatus.READY, (case.name, explanation.failure_reason)
    assert explanation.content is not None
    # Every stored legal citation is verified, by the verify alias, and cited in a kept claim.
    assert case.citations, case.name
    for citation in case.citations:
        assert citation.status is CitationStatus.VERIFIED
        assert citation.verifier_alias == Alias.VERIFY.value
        assert citation.owner.type is ObjectType.EXPLANATION
    stored = {
        c.citation_id
        for shown in explanation.content.claims()
        for c in shown.claim.citations
        if isinstance(c, SectionCitation)
    }
    assert stored == {citation.id for citation in case.citations}
    # Each cited wording is in force on the explanation's `as_of`.
    async with factory() as session:
        located = await CorpusRepository(session).located(
            {c.section_version_id for c in case.citations}
        )
    cited = {(found.statute_id, found.section_key) for found in located.values()}
    if case.name in FALLBACK:
        assert {statute for statute, _ in cited} == {FALLBACK[case.name]}, case.name
    else:
        # At least one cited section is one the decision's legal basis names.
        named = {
            target for text in case.decision.legal_basis for target in legal_basis_sections(text)
        }
        assert cited & named, (case.name, cited, named)
    for found in located.values():
        version = found.section_version
        assert version.valid_from <= explanation.as_of, case.name
        assert version.valid_to is None or explanation.as_of < version.valid_to, case.name
        assert not version.repealed
