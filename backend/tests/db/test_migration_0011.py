"""Migration 0011 (task 6.1; ADR-0021 amendment 2026-11-10, ADR-0028): a parameter cites a corpus
section version or an external snapshot, exactly one of the two; `benefits.trace` holds the
encrypted trace. Downgraded and upgraded on the test database."""

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corpus_support import seed_section_version
from raindeer.domain.ids import new_id

SOURCE_COLUMNS = {
    "source_kind",
    "source_title",
    "source_url",
    "source_published",
    "source_read_on",
    "source_snapshot",
}
ONE_KIND = "ck_parameters_one_source_kind"


def _schema(database_url: str) -> tuple[set[str], str, set[str], bool]:
    """The parameters' source columns, whether the section version is nullable, their check
    constraints, and whether `benefits.trace` exists."""
    with psycopg.connect(database_url) as connection:
        columns = connection.execute(
            "SELECT column_name, is_nullable FROM information_schema.columns"
            " WHERE table_name = 'parameters' AND column_name LIKE 'source_%'"
        ).fetchall()
        checks = connection.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid = 'parameters'::regclass"
            " AND contype = 'c'"
        ).fetchall()
        trace = connection.execute(
            "SELECT 1 FROM information_schema.columns"
            " WHERE table_name = 'benefits' AND column_name = 'trace'"
        ).fetchall()
    nullable = {row[0]: row[1] for row in columns}
    return (
        set(nullable) - {"source_section_version_id", "source_quote"},
        nullable["source_section_version_id"],
        {row[0] for row in checks},
        bool(trace),
    )


EXTERNAL_ROW = (
    "INSERT INTO parameters (id, name, value, unit, valid_from, source_kind, source_title,"
    " source_url, source_published, source_read_on, source_snapshot, source_quote,"
    " created_at, updated_at) VALUES (%s, 'test.migration', 20, 'eur', '2026-01-01', 'external',"
    " 'TEST page', 'https://example.org/test', '2026-09-26', '2026-11-10', 'kela/test.txt',"
    " 'TEST 20 e/kk', now(), now())"
)


def _parameter_ids(database_url: str) -> set[str]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT id::text FROM parameters WHERE name = 'test.migration'"
        ).fetchall()
    return {row[0] for row in rows}


def test_the_migration_downgrades_and_upgrades(
    migrated_database: str, alembic_config: Config
) -> None:
    row_id = str(new_id())
    with psycopg.connect(migrated_database) as connection:
        connection.execute(EXTERNAL_ROW, (row_id,))
    try:
        command.downgrade(alembic_config, "0010")
        try:
            downgraded = _schema(migrated_database)
            # External rows can't cite a section version: the downgrade drops them (reseedable).
            left = _parameter_ids(migrated_database)
        finally:
            command.upgrade(alembic_config, "head")
    finally:
        with psycopg.connect(migrated_database) as connection:
            connection.execute("DELETE FROM parameters WHERE name = 'test.migration'")

    columns, section_nullable, checks, trace = downgraded
    assert (columns, section_nullable, ONE_KIND in checks, trace) == (set(), "NO", False, False)
    assert left == set()
    columns, section_nullable, checks, trace = _schema(migrated_database)
    assert (columns, section_nullable, ONE_KIND in checks, trace) == (
        SOURCE_COLUMNS,
        "YES",
        True,
        True,
    )


INSERT = (
    "INSERT INTO parameters (id, name, value, unit, valid_from, source_kind,"
    " source_section_version_id, source_title, source_url, source_published, source_read_on,"
    " source_snapshot, source_quote, created_at, updated_at) VALUES (:id, :name, 20, 'eur',"
    " '2026-01-01', :kind, :section, :title, 'https://example.org/test', '2026-09-26',"
    " '2026-11-10', :snapshot, 'TEST 20 e/kk', now(), now())"
)


@pytest.mark.parametrize(
    ("kind", "with_section", "title", "snapshot"),
    [
        ("corpus", True, "TEST page", "kela/test.txt"),
        ("external", True, "TEST page", "kela/test.txt"),
        ("external", False, None, "kela/test.txt"),
        ("external", False, "TEST page", None),
        ("corpus", False, None, None),
        ("other", False, "TEST page", "kela/test.txt"),
    ],
)
async def test_a_row_is_exactly_one_kind(
    session: AsyncSession,
    kind: str,
    with_section: bool,
    title: str | None,
    snapshot: str | None,
) -> None:
    version = await seed_section_version(session)
    values = {
        "id": new_id(),
        "name": "test.one_kind",
        "kind": kind,
        "section": version.id if with_section else None,
        "title": title,
        "snapshot": snapshot,
    }

    with pytest.raises(IntegrityError, match=ONE_KIND):
        async with session.begin_nested():
            await session.execute(text(INSERT), values)


async def test_rows_of_either_kind_are_accepted(session: AsyncSession) -> None:
    version = await seed_section_version(session)
    await session.execute(
        text(
            "INSERT INTO parameters (id, name, value, unit, valid_from, source_kind,"
            " source_section_version_id, source_quote, created_at, updated_at)"
            " VALUES (:id, 'test.corpus', 70, 'percent', '2026-01-01', 'corpus', :section,"
            " 'TEST 70 prosenttia', now(), now())"
        ),
        {"id": new_id(), "section": version.id},
    )
    await session.execute(
        text(INSERT),
        {
            "id": new_id(),
            "name": "test.external",
            "kind": "external",
            "section": None,
            "title": "TEST page",
            "snapshot": "kela/test.txt",
        },
    )
