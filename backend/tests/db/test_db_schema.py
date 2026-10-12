"""Case-file migration, append-only events and the foreign keys between case-file rows."""

import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from case_samples import make_document, make_event, make_extraction, make_fact, seed_owner
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from raindeer.db.models import Base, include_in_migrations
from raindeer.db.repositories import (
    DocumentRepository,
    EventRepository,
    ExtractionRepository,
    FactRepository,
)
from raindeer.domain.ids import new_id

CASE_FILE_TABLES = set(Base.metadata.tables)


def _public_tables(database_url: str) -> set[str]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {row[0] for row in rows}


def _functions(database_url: str) -> set[str]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT proname FROM pg_proc WHERE proname LIKE 'raindeer_%'"
        ).fetchall()
    return {row[0] for row in rows}


def test_downgrade_to_the_baseline_and_upgrade_again(
    migrated_database: str, alembic_config: Config
) -> None:
    command.downgrade(alembic_config, "0001")
    try:
        after_downgrade = _public_tables(migrated_database)
        functions_after_downgrade = _functions(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")

    assert not after_downgrade & CASE_FILE_TABLES
    assert "procrastinate_jobs" in after_downgrade
    assert functions_after_downgrade == set()
    assert _public_tables(migrated_database) >= CASE_FILE_TABLES


def _nullable_decision_columns(database_url: str) -> set[str]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'decisions'"
            " AND column_name IN ('authority', 'benefit', 'decision_date')"
            " AND is_nullable = 'YES'"
        ).fetchall()
    return {row[0] for row in rows}


def test_incomplete_decisions_migration_down_and_up(
    migrated_database: str, alembic_config: Config
) -> None:
    command.downgrade(alembic_config, "0004")
    try:
        after_downgrade = _nullable_decision_columns(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")

    assert after_downgrade == set()
    assert _nullable_decision_columns(migrated_database) == {
        "authority",
        "benefit",
        "decision_date",
    }


async def test_migration_matches_the_models(db_connection: AsyncConnection) -> None:
    def diff(connection: Connection) -> list[object]:
        context = MigrationContext.configure(
            connection, opts={"include_name": include_in_migrations, "compare_type": True}
        )
        return list(compare_metadata(context, Base.metadata))

    assert await db_connection.run_sync(diff) == []


async def test_update_on_events_raises(session: AsyncSession) -> None:
    owner = await seed_owner(session)

    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE events SET actor_id = 'someone' WHERE user_id = :user_id"),
                {"user_id": owner.user_id},
            )


async def test_update_on_events_raises_even_without_matching_rows(session: AsyncSession) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text("UPDATE events SET actor_id = 'someone' WHERE false"))


async def test_events_can_be_deleted(session: AsyncSession) -> None:
    # delete_account removes a user's events (ADR-0009).
    owner = await seed_owner(session)
    event = make_event(owner.user_id, command="update_preferences")
    repository = EventRepository(session, owner.user_id)
    await repository.add(event)

    await session.execute(text("DELETE FROM events WHERE id = :id"), {"id": event.id})

    assert await repository.get(event.id) is None


async def test_origin_event_is_checked_at_commit_not_at_insert(session: AsyncSession) -> None:
    # Commands insert objects first and their event last (ADR-0008).
    owner = await seed_owner(session)
    event = make_event(owner.user_id, command="answer_onboarding")
    await FactRepository(session, owner.cipher).add(
        make_fact(owner).evolve(origin_event_id=event.id)
    )
    await EventRepository(session, owner.user_id).add(event)

    await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_origin_event_must_exist(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await FactRepository(session, owner.cipher).add(
                make_fact(owner).evolve(origin_event_id=new_id())
            )


async def test_references_must_stay_within_one_user(session: AsyncSession) -> None:
    user_a = await seed_owner(session)
    user_b = await seed_owner(session)
    await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await FactRepository(session, user_a.cipher).add(
                make_fact(user_a).evolve(origin_event_id=user_b.event_id)
            )
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await ExtractionRepository(session, user_a.cipher).add(
                make_extraction(user_a).evolve(document_id=user_b.document_id)
            )
    foreign_fact = make_fact(user_b)
    await FactRepository(session, user_b.cipher).add(foreign_fact)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await FactRepository(session, user_a.cipher).add(
                make_fact(user_a).evolve(supersedes_id=foreign_fact.id)
            )


async def test_superseded_fact_must_exist(session: AsyncSession) -> None:
    owner = await seed_owner(session)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await FactRepository(session, owner.cipher).add(
                make_fact(owner).evolve(supersedes_id=new_id())
            )


async def test_a_file_hash_is_unique_per_user(session: AsyncSession) -> None:
    # A repeated upload returns the existing document (ADR-0015); another user's same file is
    # a separate document.
    user_a = await seed_owner(session)
    user_b = await seed_owner(session)
    document = make_document(user_a)
    await DocumentRepository(session, user_a.cipher).add(document)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await DocumentRepository(session, user_a.cipher).add(
                make_document(user_a).evolve(sha256=document.sha256)
            )
    await DocumentRepository(session, user_b.cipher).add(
        make_document(user_b).evolve(sha256=document.sha256)
    )
