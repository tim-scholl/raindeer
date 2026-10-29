"""The corpus tools on the recorded fixtures, synced into the test database (task 5.10): 5.4's
table cases through `get_section`, and `expand` across amendments. Each test syncs once and
checks every case, since a sync of the fixtures takes seconds."""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_history import CASES, Case
from test_corpus_ingest import sync

from raindeer.corpus.tools import NOT_COVERED, Expansion, get_section
from raindeer.corpus.tools import expand as expand_section
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, SectionVersion


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def mismatches(case: Case, found: SectionVersion | str) -> list[str]:
    """How `found` differs from the case; the history's `latest_act` isn't stored on a row."""
    expect = case.expect
    if expect.not_covered:
        return [] if found == NOT_COVERED else [f"expected not_covered, got {found!r}"]
    if not isinstance(found, SectionVersion):
        return [f"expected a wording, got {found!r}"]
    checks: list[tuple[str, object, object]] = [
        ("original_version", found.original_version, expect.original_version),
        ("valid_from", found.valid_from, expect.valid_from),
        ("temporary", found.temporary, expect.temporary),
        ("repealed", found.repealed, expect.repealed),
        ("validity_uncertain", found.validity_uncertain, expect.validity_uncertain),
    ]
    if "valid_to" in expect.model_fields_set:
        checks.append(("valid_to", found.valid_to, expect.valid_to))
    wrong = [f"{name}: {got!r} != {want!r}" for name, got, want in checks if got != want]
    if expect.text_contains is not None and expect.text_contains not in "\n".join(
        found.subsections
    ):
        wrong.append(f"text lacks {expect.text_contains!r}")
    return wrong


async def test_the_table_cases_pass_through_get_section_on_the_database(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    for statute_id in sorted({case.statute for case in CASES}):
        await sync(session_factory, statute_id)
    assert {case.language for case in CASES} == set(Language)

    failures: dict[str, list[str]] = {}
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        for case in CASES:
            found = await get_section(corpus, case.statute, case.section, case.date, case.language)
            wrong = mismatches(case, found)
            if wrong:
                failures[case.name] = wrong
    assert failures == {}


async def test_expand_follows_the_references_in_force_on_the_date(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    for statute_id in ("938/2014", "434/2003"):
        await sync(session_factory, statute_id, languages=(Language.FIN,))

    async with session_factory() as session:
        corpus = CorpusRepository(session)

        async def expand(key: str, day: date) -> Expansion:
            found = await get_section(corpus, "938/2014", key, day, Language.FIN)
            assert isinstance(found, SectionVersion)
            expansion = await expand_section(corpus, found.id, day)
            assert isinstance(expansion, Expansion)
            return expansion

        def targets(expansion: Expansion) -> set[tuple[str, str]]:
            return {(s.statute_id, s.section_key) for s in expansion.references}

        today = date(2026, 10, 29)
        assert ("938/2014", "34") in targets(await expand("36", today))
        # § 34 is cited by § 36 in force on the same day.
        s34 = await expand("34", today)
        assert ("938/2014", "36") in {(s.statute_id, s.section_key) for s in s34.referenced_by}

        # 632/2026's § 38 (from 1.1.2027) cites hallintolaki § 50; the enacted wording doesn't.
        new_38 = await get_section(corpus, "938/2014", "38", date(2027, 1, 1), Language.FIN)
        assert isinstance(new_38, SectionVersion)
        assert new_38.original_version == "20260632"
        new = await expand("38", date(2027, 1, 1))
        assert ("434/2003", "50") in targets(new)
        hallintolaki_50 = next(s for s in new.references if s.statute_id == "434/2003")
        served = await get_section(corpus, "434/2003", "50", date(2027, 1, 1), Language.FIN)
        assert hallintolaki_50.section_version == served
        old = await expand("38", date(2026, 12, 31))
        assert ("434/2003", "50") not in targets(old)
