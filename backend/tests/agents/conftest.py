"""Command services on the test database for the agent tool tests.

They share the per-test connection, each session in a savepoint, and everything is rolled back
afterwards. Sessions are counted, so a test can check that none is open while the model answers.
"""

from collections.abc import AsyncIterator

import pytest
from agent_support import TEST_PROVIDER, CountingSessions, FixedClock
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.storage.memory import InMemoryDocumentStore


@pytest.fixture
def sessions(db_connection: AsyncConnection) -> CountingSessions:
    return CountingSessions(
        async_sessionmaker(
            bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
    )


@pytest.fixture
async def services(
    db_connection: AsyncConnection, sessions: CountingSessions
) -> AsyncIterator[CommandServices]:
    yield CommandServices(
        session_factory=sessions,  # type: ignore[arg-type]
        key_provider=TEST_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FixedClock(),
        registry=registry,
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
