"""Command services bound to the test database.

`services` shares the per-test connection: each dispatch runs in a savepoint and everything is
rolled back after the test. `committed` really commits (needed to show concurrent
requests), and deletes the users it saw afterwards.
"""

import dataclasses
from collections.abc import AsyncIterator, Mapping
from uuid import UUID

import pytest
from command_support import EFFECTS, TEST_PROVIDER, Committed, FixedClock, fake_registry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker, create_async_engine

from raindeer.commands import registry
from raindeer.commands._benefits import RECOMPUTE_TASK
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import Settings
from raindeer.storage.memory import InMemoryDocumentStore


@pytest.fixture(autouse=True)
def _clear_effects() -> None:
    EFFECTS.clear()


@pytest.fixture
def recomputations(services: CommandServices, monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    """The users whose benefits a command asked to recompute after its commit: the
    `recompute_benefits` jobs it queued (task 6.7)."""
    requested: list[UUID] = []
    jobs = services.jobs
    assert isinstance(jobs, InMemoryJobQueue)
    defer = jobs.defer

    async def record(task: str, args: Mapping[str, str], *, lock: str | None) -> None:
        if task == RECOMPUTE_TASK:
            requested.append(UUID(args["user_id"]))
        await defer(task, args, lock=lock)

    monkeypatch.setattr(jobs, "defer", record)
    return requested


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
        clock=FixedClock(),
        registry=registry,
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def fake_services(services: CommandServices) -> CommandServices:
    return dataclasses.replace(services, registry=fake_registry)


@pytest.fixture
async def committed(migrated_database: str) -> AsyncIterator[Committed]:
    engine = create_async_engine(Settings(database_url=migrated_database).sqlalchemy_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    services = CommandServices(
        session_factory=factory,
        key_provider=TEST_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FixedClock(),
        registry=registry,
    )
    committed = Committed(services)
    try:
        yield committed
    finally:
        async with engine.begin() as connection:
            # Users by id, or by subject when a test failed before it learned the id.
            users = "SELECT id FROM users WHERE id = ANY(:ids) OR keycloak_sub = ANY(:subs)"
            params = {"ids": committed.user_ids, "subs": committed.keycloak_subs}
            # Deleting events sets users.origin_event_id to NULL (ADR-0009 deletion order).
            for table in (
                "chat_messages",
                "explanations",
                "notifications",
                "findings",
                "facts",
                "deadlines",
                "obligations",
                "drafts",
                "scenarios",
                "decisions",
                "extractions",
                "documents",
                "events",
                "user_keys",
            ):
                await connection.execute(
                    text(f"DELETE FROM {table} WHERE user_id IN ({users})"), params
                )
            await connection.execute(text(f"DELETE FROM users WHERE id IN ({users})"), params)
        await engine.dispose()
