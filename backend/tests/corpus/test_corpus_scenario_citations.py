"""The scenario specs' cited sections on the recorded fixtures, synced into the test database
(task 6.9, ADR-0029): each resolves through `get_section` on today's date in Helsinki in Finnish
and Swedish, isn't repealed, and contains its quote."""

from collections.abc import AsyncIterator
from datetime import date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import sync

from raindeer.commands._framework.context import HELSINKI
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.scenarios import ScenarioSpec
from raindeer.scenarios.catalog import load_scenario_specs
from raindeer.scenarios.citations import unresolved_sources

SPECS = load_scenario_specs()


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


async def test_every_cited_section_resolves_today(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    cited = sorted(
        {
            item.source.statute
            for spec in SPECS.values()
            for item in spec.what_changes
            if item.source is not None
        }
    )
    assert cited
    for statute_id in cited:
        await sync(session_factory, statute_id)

    async with session_factory() as session:
        problems = await unresolved_sources(SPECS.values(), CorpusRepository(session), today())
    assert problems == []


async def test_a_section_the_corpus_doesnt_serve_is_reported(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "938/2014")
    spec = next(iter(SPECS.values()))
    dump = spec.model_dump(mode="json")
    source = {"statute": "938/2014", "section": "20", "quote": {"fi": "TEST", "sv": "TEST"}}
    item = {"code": "x", "kind": "reminder", "text_en": "x", "source": source}
    missing = item | {
        "code": "y",
        "source": source | {"section": "999"},
    }
    broken = ScenarioSpec.model_validate(dump | {"what_changes": [item, missing]})

    async with session_factory() as session:
        problems = await unresolved_sources([broken], CorpusRepository(session), today())
    assert len(problems) == 4
    assert [p for p in problems if "the quote isn't in the wording" in p].__len__() == 2
    assert [p for p in problems if "not_found" in p].__len__() == 2
