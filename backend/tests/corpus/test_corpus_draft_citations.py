"""The draft specs' required citations on the recorded fixtures, synced into the test database
(task 7.9, ADR-0025): each resolves through `get_section` on today's date in Helsinki in every
letter language, isn't repealed, and contains its quote. The sync of the cited acts takes
seconds, so one test checks every citation."""

from collections.abc import AsyncIterator
from datetime import date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import sync

from raindeer.commands._framework.context import HELSINKI
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language
from raindeer.domain.kinds import Locale
from raindeer.drafts.catalog import DraftSpec, load_draft_specs
from raindeer.drafts.citations import unresolved_citations

SPECS = load_draft_specs()


def today() -> date:
    # Deadlines and dates are Europe/Helsinki's (AGENTS.md).
    return datetime.now(HELSINKI).date()


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_every_required_citation_resolves_today(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    cited = sorted({c.statute for spec in SPECS.values() for c in spec.required_citations})
    assert cited
    for statute_id in cited:
        await sync(session_factory, statute_id)

    async with session_factory() as session:
        problems = await unresolved_citations(SPECS.values(), CorpusRepository(session), today())
    assert problems == []


async def test_a_citation_the_corpus_doesnt_serve_is_reported(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "434/2003", languages=(Language.FIN,))
    spec = SPECS[next(iter(SPECS))]
    citation = {
        "statute": "434/2003",
        "section": "49d",
        "quote": {"fi": "TEST not in the section", "sv": "TEST"},
    }
    missing = {"statute": "434/2003", "section": "999", "quote": {"fi": "TEST", "sv": "TEST"}}
    broken = DraftSpec.model_validate(
        spec.model_dump() | {"required_citations": [citation, missing], "languages": [Locale.FI]}
    )

    async with session_factory() as session:
        problems = await unresolved_citations([broken], CorpusRepository(session), today())
    assert len(problems) == 2
    assert "the quote isn't in the wording" in problems[0]
    assert "not_found" in problems[1]
