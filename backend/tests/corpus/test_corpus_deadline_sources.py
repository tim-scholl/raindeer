"""Every Finlex source of the deadline table resolves in the corpus (task 6.3, ADR-0018): its
anchor, read on the day it was checked, gives a section version whose text contains the quoted
words. The recorded fixtures are synced into the test database once."""

import re
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import sync

from raindeer.corpus.tools import get_section
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, SectionVersion
from raindeer.engines.deadlines import sources
from raindeer.engines.deadlines.sources import LegalSource

FINLEX_SOURCES = [
    s for s in vars(sources).values() if isinstance(s, LegalSource) and s.anchor is not None
]


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def _words(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


async def test_every_finlex_source_resolves_and_contains_its_quote(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    for statute_id in sorted({s.statute_id for s in FINLEX_SOURCES}):
        await sync(session_factory, statute_id, languages=(Language.FIN,))

    failures: list[str] = []
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        for source in FINLEX_SOURCES:
            anchor = source.anchor
            assert anchor is not None
            found = await get_section(
                corpus, anchor.statute_id, anchor.section_key, source.checked_on, Language.FIN
            )
            name = f"{source.statute_id} {source.section}"
            if not isinstance(found, SectionVersion):
                failures.append(f"{name}: no wording served on {source.checked_on}: {found!r}")
                continue
            chosen = (
                found.subsections
                if anchor.subsection is None
                else found.subsections[anchor.subsection - 1 : anchor.subsection]
            )
            if _words(source.text) not in _words(" ".join(chosen)):
                failures.append(f"{name}: the quote isn't in the wording: {chosen!r}")
    assert failures == []
