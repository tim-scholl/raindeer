"""The token key the stub JWKS serves, and what only the integration tests use: event checks and
raw table dumps. What the seed shares with them is in `raindeer.dev.support`."""

import base64
from typing import Any
from uuid import UUID

from sqlalchemy import text

from auth_support import new_rsa_key
from raindeer.commands._framework import CommandServices
from raindeer.dev.support import Api
from raindeer.domain.actors import ActorKind

TEST_MASTER_KEY = base64.b64encode(b"\x5a" * 32).decode()
KEY = new_rsa_key()


class Steps:
    """Checks that each step wrote exactly the expected events, with the right actor."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self.seen = 0

    async def expect(self, user_id: UUID, *events: tuple[str, ActorKind, str]) -> None:
        stored = await self.api.events(user_id)
        new = [(e.command, e.actor_kind, e.actor_id) for e in stored[self.seen :]]
        assert new == list(events), new
        self.seen = len(stored)


async def copy_table(services: CommandServices, table: str) -> bytes:
    """The table as `COPY ... TO STDOUT` writes it: bytea as `\\x` and hex."""
    chunks = []
    async with services.session_factory() as session:
        connection = await session.connection()
        raw = await connection.get_raw_connection()
        psycopg_connection: Any = raw.driver_connection
        # Table names come from the catalog, never from input.
        statement = f"COPY {table} TO STDOUT"
        async with psycopg_connection.cursor() as cursor, cursor.copy(statement) as copy:
            async for data in copy:
                chunks.append(bytes(data))
    return b"".join(chunks)


async def public_tables(services: CommandServices) -> list[str]:
    async with services.session_factory() as session:
        result = await session.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
            )
        )
        return list(result.scalars())
