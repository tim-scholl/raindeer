"""Case-file migration, append-only events and the foreign keys between case-file rows."""

import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from case_samples import (
    make_deadline,
    make_document,
    make_event,
    make_extraction,
    make_fact,
    make_notification,
    seed_owner,
)
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from raindeer.db.models import Base, include_in_migrations
from raindeer.db.repositories import (
    DeadlineRepository,
    DocumentRepository,
    EventRepository,
    ExtractionRepository,
    FactRepository,
    NotificationRepository,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineKind, NotificationChannel
from raindeer.domain.refs import ObjectRef, ObjectType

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


def _columns(database_url: str) -> set[tuple[str, str]]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT table_name, column_name FROM information_schema.columns"
            " WHERE (table_name, column_name) IN"
            " (('notifications', 'lead_days'), ('obligations', 'dtstart'),"
            " ('users', 'email_reminders'))"
        ).fetchall()
    return {(row[0], row[1]) for row in rows}


def _indexes(database_url: str) -> set[str]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
            " AND tablename IN ('deadlines', 'notifications')"
        ).fetchall()
    return {row[0] for row in rows}


DEADLINE_INDEXES = {
    "uq_deadlines_user_id_source_decision_id_kind",
    "uq_notifications_user_id_object_type_object_id_channel_send_at",
    "ix_notifications_status_send_at",
}


def _insert_users_before_0006(database_url: str) -> tuple[str, str]:
    active, deleted = str(new_id()), str(new_id())
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO users (id, keycloak_sub, locale, plain_language, status, deleted_at,"
            " created_at, updated_at) VALUES"
            " (%s, %s, 'fi', false, 'active', NULL, now(), now()),"
            " (%s, NULL, NULL, NULL, 'deleted', now(), now(), now())",
            (active, f"TEST-{active}", deleted),
        )
    return active, deleted


def _email_reminders(database_url: str, user_ids: tuple[str, str]) -> list[bool | None]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT email_reminders FROM users WHERE id = ANY(%s::uuid[]) ORDER BY status",
            (list(user_ids),),
        ).fetchall()
        connection.execute("DELETE FROM users WHERE id = ANY(%s::uuid[])", (list(user_ids),))
    return [row[0] for row in rows]


def test_deadlines_migration_down_and_up(migrated_database: str, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "0005")
    try:
        columns_after_downgrade = _columns(migrated_database)
        indexes_after_downgrade = _indexes(migrated_database)
        users = _insert_users_before_0006(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")

    # An existing user gets email reminders on; a tombstone keeps no preference (ADR-0019).
    assert _email_reminders(migrated_database, users) == [True, None]

    assert columns_after_downgrade == set()
    assert not indexes_after_downgrade & DEADLINE_INDEXES
    assert _columns(migrated_database) == {
        ("notifications", "lead_days"),
        ("obligations", "dtstart"),
        ("users", "email_reminders"),
    }
    assert _indexes(migrated_database) >= DEADLINE_INDEXES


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


async def test_one_deadline_per_decision_and_kind(session: AsyncSession) -> None:
    # ADR-0018: the review proposes one deadline per decision and kind.
    owner = await seed_owner(session)
    deadlines = DeadlineRepository(session, owner.cipher)
    await deadlines.add(make_deadline(owner))

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await deadlines.add(make_deadline(owner))
    # Another kind for the same decision, and deadlines without a decision, are fine.
    await deadlines.add(make_deadline(owner).evolve(kind=DeadlineKind.APPEAL))
    await deadlines.add(make_deadline(owner).evolve(source_decision_id=None))
    await deadlines.add(make_deadline(owner).evolve(source_decision_id=None))


async def test_a_notification_is_scheduled_once(session: AsyncSession) -> None:
    # ADR-0019: one notification per object, channel and send time makes scheduling idempotent.
    owner = await seed_owner(session)
    notifications = NotificationRepository(session, owner.cipher)
    notification = make_notification(owner)
    await notifications.add(notification)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await notifications.add(
                make_notification(owner).evolve(object_ref=notification.object_ref)
            )
    await notifications.add(
        make_notification(owner).evolve(
            object_ref=notification.object_ref, channel=NotificationChannel.IN_APP
        )
    )
    await notifications.add(
        make_notification(owner).evolve(
            object_ref=ObjectRef(type=ObjectType.OBLIGATION, id=notification.object_ref.id)
        )
    )
