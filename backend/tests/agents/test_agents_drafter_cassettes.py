"""The drafter on its recorded runs (task 7.14): every golden case of the specs with drafted
fields gets its text `ready`, each drafted field with verified claims, no digit in what the model
wrote, and its legal citations verified and served on the decision's period start. Aleksi's
appeal of his September housing allowance decision cites 938/2014. Replays
evals/fixtures/llm/agents/draft/ (`just record-draft`) on the corpus fixtures, all in the test's
transaction."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.commands._draft_text import drafted_fields
from raindeer.commands._explanations import explained_as_of
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import SectionCitation, TextRun
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import CitationStatus, DraftStatus, DraftTextStatus
from raindeer.evals.agents.draft_cases import (
    CASSETTES_DIR,
    DraftedCase,
    draft_case,
    draft_cases,
    replay_client,
)
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.llm.aliases import Alias

SETTINGS = replay_settings()
EXPECTED = {
    "appeal-aleksi-housing-allowance-revised",
    "appeal-mikael-bostadsbidrag",
    "appeal-aleksi-yleistuki",
    "change_report-aleksi-yleistuki",
    "change_report-aleksi-housing-allowance-revised",
    "change_report-mikael-bostadsbidrag",
    "reconsideration_request-jari-toimeentulotuki",
}
# The acts each case's letter cites: its benefit's act, and for toimeentulotuki the
# administrative procedure act's reconsideration sections (the specs' required citations).
ACTS = {
    "appeal-aleksi-housing-allowance-revised": {"938/2014"},
    "appeal-mikael-bostadsbidrag": {"938/2014"},
    "appeal-aleksi-yleistuki": {"48/2026"},
    "change_report-aleksi-yleistuki": {"48/2026"},
    "change_report-aleksi-housing-allowance-revised": {"938/2014"},
    "change_report-mikael-bostadsbidrag": {"938/2014"},
    "reconsideration_request-jari-toimeentulotuki": {"1412/1997", "434/2003"},
}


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
    assert recorded == EXPECTED == {case.name for case in draft_cases()}


async def test_each_golden_case_gets_verified_drafted_text(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    services = services_on(factory)
    drafted: list[DraftedCase] = []
    for case in draft_cases():
        llm = replay_client(SETTINGS, case.name)
        try:
            drafted.append(await draft_case(services, case, llm))
        finally:
            await llm.aclose()

    for result in drafted:
        await _check(factory, result)
    # The Swedish letters are drafted in Swedish.
    assert {r.case.name for r in drafted if r.draft.language.value == "sv"} == {
        "appeal-mikael-bostadsbidrag",
        "change_report-mikael-bostadsbidrag",
    }


async def _check(factory: async_sessionmaker[AsyncSession], result: DraftedCase) -> None:
    name, draft = result.case.name, result.draft
    assert draft.text_status is DraftTextStatus.READY, (name, draft.text_failure_reason)
    assert draft.status is DraftStatus.DRAFTING
    assert draft.drafted is not None and draft.body is not None
    # Every drafted field kept a claim; its text is in the letter.
    for field in drafted_fields(result.case.spec):
        assert field.name in draft.drafted.fields, (name, field.name)
        written = draft.fields[field.name]
        assert isinstance(written, str) and written and written in draft.body, (name, field.name)
    # No digit in a text run the model wrote: values and section numbers come from the system.
    for shown in draft.drafted.claims():
        for part in shown.claim.parts:
            if isinstance(part, TextRun):
                assert not any(char.isnumeric() for char in part.text), name
    # Every stored legal citation is verified by the verify alias and cited in a kept claim.
    assert result.citations, name
    for citation in result.citations:
        assert citation.status is CitationStatus.VERIFIED
        assert citation.verifier_alias == Alias.VERIFY.value
        assert citation.owner == ObjectRef(type=ObjectType.DRAFT, id=draft.id)
    stored = {
        c.citation_id
        for shown in draft.drafted.claims()
        for c in shown.claim.citations
        if isinstance(c, SectionCitation)
    }
    assert stored == {citation.id for citation in result.citations}, name
    # Each cited wording is of the letter's acts and in force on the decision's period start.
    as_of = explained_as_of(result.decision)
    assert as_of is not None
    async with factory() as session:
        located = await CorpusRepository(session).located(
            {c.section_version_id for c in result.citations}
        )
    assert {found.statute_id for found in located.values()} <= ACTS[name], name
    for found in located.values():
        version = found.section_version
        assert version.valid_from <= as_of, name
        assert version.valid_to is None or as_of < version.valid_to, name
        assert not version.repealed
    if name == "appeal-aleksi-housing-allowance-revised":
        # The phase's story: verified grounds citing the housing allowance act.
        grounds = draft.drafted.fields["grounds"]
        cited = {
            c.section_version_id
            for shown in grounds.claims
            for c in shown.claim.citations
            if isinstance(c, SectionCitation)
        }
        assert {located[id].statute_id for id in cited} == {"938/2014"}
