"""Export and deletion cover every user-owned table (task 1.10).

The table list comes from the metadata (`user_tables.py`). The seeded tests write one sample row
into every case table for two users, then export or delete one of them.
"""

from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import pytest
from case_samples import (
    CASE_REPOSITORIES,
    CASE_SAMPLES,
    NOW,
    SENTINEL,
    TEST_PROVIDER,
    Owner,
    seed_owner,
)
from sqlalchemy import Column, ForeignKey, LargeBinary, MetaData, Table, Uuid, text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker
from user_tables import missing_from_deletion, missing_from_export, user_owned_tables

from raindeer.commands import registry
from raindeer.commands._framework import Actor, CommandServices, InMemoryJobQueue, dispatch
from raindeer.db.models import Base
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.db.repositories.deletion import case_tables
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import UserStatus
from raindeer.queries._view import ViewNotFoundError, open_view
from raindeer.queries.export import load_export
from raindeer.storage.memory import InMemoryDocumentStore


class Clock:
    def now(self) -> Any:
        return NOW


@pytest.fixture
async def services(db_connection: AsyncConnection) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    yield CommandServices(
        session_factory=factory,
        key_provider=TEST_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=Clock(),
        registry=registry,
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def _seed_everything(services: CommandServices) -> tuple[Owner, dict[str, set[UUID]]]:
    """A user with one sample per case table (documents and decisions: two each)."""
    async with services.session_factory() as session, session.begin():
        owner = await seed_owner(session)
        for table, build in CASE_SAMPLES.items():
            await CASE_REPOSITORIES[table](session, owner.cipher).add(build(owner))
    async with services.session_factory() as session:
        seeded = {
            table: {obj.id for obj in await repository(session, owner.cipher).list()}
            for table, repository in CASE_REPOSITORIES.items()
        }
    return owner, seeded


async def _row_counts(services: CommandServices, user_id: UUID) -> dict[str, int]:
    async with services.session_factory() as session:
        return {
            table: (
                await session.execute(
                    text(f"SELECT count(*) FROM {table} WHERE user_id = :id"), {"id": user_id}
                )
            ).scalar_one()
            for table in sorted(user_owned_tables(Base.metadata))
        }


def _with_extra_table() -> MetaData:
    """The real metadata plus one new user-owned table that nothing knows about."""
    metadata = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(metadata)
    Table(
        "widgets",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column("user_id", Uuid, ForeignKey("users.id")),
        Column("secret", LargeBinary),
    )
    return metadata


def test_user_owned_tables_are_the_case_tables_events_and_keys() -> None:
    assert user_owned_tables(Base.metadata) == {*CASE_SAMPLES, "events", "user_keys"}


def test_export_and_deletion_cover_every_user_owned_table() -> None:
    assert missing_from_export(Base.metadata) == set()
    assert missing_from_deletion(Base.metadata) == set()


def test_a_new_user_owned_table_fails_the_export_check() -> None:
    metadata = _with_extra_table()
    assert missing_from_export(metadata) == {"widgets"}
    # Deletion reads the same metadata, so it covers the new table on its own.
    assert missing_from_deletion(metadata) == set()
    assert "widgets" in {table.name for table in case_tables(metadata)}


def test_deletion_order_removes_referencing_rows_first() -> None:
    order = [table.name for table in case_tables(Base.metadata)]
    assert set(order) == set(CASE_SAMPLES)
    # Not deferred: these must go before the documents and decisions they point to.
    for child, parent in [
        ("extractions", "documents"),
        ("decisions", "documents"),
        ("deadlines", "decisions"),
    ]:
        assert order.index(child) < order.index(parent)


async def test_export_contains_every_seeded_object(services: CommandServices) -> None:
    owner, seeded = await _seed_everything(services)
    await _seed_everything(services)  # another user's rows stay out

    async with open_view(services, owner.user_id) as ctx:
        bundle = await load_export(ctx, exported_at=NOW, store=services.document_store)

    exported = {
        table: {obj.id for obj in getattr(bundle.objects, table)}
        for table in type(bundle.objects).model_fields
    }
    assert exported == seeded
    # Counts for the exported tables; that no user-owned table is missing from the export is
    # test_export_and_deletion_cover_every_user_owned_table's job.
    counts = await _row_counts(services, owner.user_id)
    assert {table: len(ids) for table, ids in exported.items()} == {
        table: count for table, count in counts.items() if table in exported
    }
    assert [event.id for event in bundle.events] == [owner.event_id]
    assert bundle.user.id == owner.user_id
    # Decrypted: the sentinels in the encrypted columns are readable in the bundle.
    assert SENTINEL in bundle.model_dump_json()


async def test_deletion_leaves_only_the_tombstone_and_its_event(services: CommandServices) -> None:
    owner, _ = await _seed_everything(services)
    other, _ = await _seed_everything(services)
    other_counts = await _row_counts(services, other.user_id)

    result = await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(owner.user_id),
        user_id=owner.user_id,
        idempotency_key=new_id(),
    )

    counts = await _row_counts(services, owner.user_id)
    assert counts == {table: int(table == "events") for table in counts}
    assert await _row_counts(services, other.user_id) == other_counts
    async with services.session_factory() as session:
        tombstone = await UserRepository(session).get(owner.user_id)
        event_ids = (
            await session.execute(
                text("SELECT id FROM events WHERE user_id = :id"), {"id": owner.user_id}
            )
        ).scalars()
        assert list(event_ids) == [result.event_id]
    assert tombstone is not None and tombstone.status is UserStatus.DELETED


async def test_ciphertexts_captured_before_deletion_cannot_be_decrypted(
    services: CommandServices,
) -> None:
    owner, _ = await _seed_everything(services)
    captured = await _ciphertexts(services, owner.user_id)
    async with services.session_factory() as session:
        wrapped = await UserKeyRepository(session).get(owner.user_id)
    assert wrapped is not None
    encrypted_tables = {
        table.name
        for table in case_tables(Base.metadata)
        if any(isinstance(column.type, LargeBinary) for column in table.c)
    }
    assert {table for table, *_ in captured} == encrypted_tables
    # Before: the user's key opens every captured value.
    for table, column, row_id, blob in captured:
        owner.cipher.decrypt(table, column, row_id, blob)

    await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(owner.user_id),
        user_id=owner.user_id,
        idempotency_key=new_id(),
    )

    # After: the wrapped key is gone from the database, so the master key alone can't recover
    # the user's key, and the app can't open the user's data any more.
    async with services.session_factory() as session:
        assert await UserKeyRepository(session).get(owner.user_id) is None
        left = await session.execute(
            text("SELECT count(*) FROM user_keys WHERE wrapped_dek = :wrapped"),
            {"wrapped": wrapped.wrapped},
        )
        assert left.scalar_one() == 0
    with pytest.raises(ViewNotFoundError):
        async with open_view(services, owner.user_id):
            pass


async def _ciphertexts(
    services: CommandServices, user_id: UUID
) -> list[tuple[str, str, UUID, bytes]]:
    """Every non-null encrypted value of the user's case rows, as a dump would show them."""
    captured = []
    async with services.session_factory() as session:
        for table in case_tables(Base.metadata):
            for column in table.c:
                if not isinstance(column.type, LargeBinary):
                    continue
                rows = await session.execute(
                    text(
                        f"SELECT id, {column.name} FROM {table.name} "
                        f"WHERE user_id = :id AND {column.name} IS NOT NULL"
                    ),
                    {"id": user_id},
                )
                captured += [(table.name, column.name, row.id, row[1]) for row in rows]
    return captured
