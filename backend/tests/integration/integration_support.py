"""The HTTP client the integration tests act through, the token key the stub JWKS serves, and
what the tests share: a clock they can set, model answers from cassettes, raw table dumps."""

import base64
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import httpx2
from sqlalchemy import text

from auth_support import new_rsa_key, signed_token
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import EventRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Event
from raindeer.llm.replay import CassetteMissError, ReplayTransport

TEST_MASTER_KEY = base64.b64encode(b"\x5a" * 32).decode()
KEY = new_rsa_key()


class SettableClock:
    """The system time until a test sets `value`: uploads land on a golden receipt date."""

    def __init__(self) -> None:
        self.value: datetime | None = None

    def now(self) -> datetime:
        return self.value or datetime.now(UTC)


class MultiCassetteTransport(httpx2.AsyncBaseTransport):
    """Answers each model request from the first of several cassettes that recorded it: intake's
    OCR, classification and extraction were recorded one stage and document per cassette."""

    def __init__(self, cassettes: Sequence[Path]) -> None:
        self._transports = [ReplayTransport("replay", path) for path in cassettes]

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        miss: CassetteMissError | None = None
        for transport in self._transports:
            try:
                return await transport.handle_async_request(request)
            except CassetteMissError as error:
                miss = error
        assert miss is not None, "no cassettes given"
        raise miss


@dataclass
class Api:
    """A client acting for one Keycloak subject, and the services behind the app."""

    client: httpx.AsyncClient
    services: CommandServices
    sub: str
    user_ids: list[UUID] = field(default_factory=list)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {signed_token(KEY, sub=self.sub)}"}

    async def get(self, path: str) -> Any:
        response = await self.client.get(path, headers=self.headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response.json()

    async def command(self, name: str, body: dict[str, Any], key: UUID | None = None) -> Any:
        headers = {**self.headers, "Idempotency-Key": str(key or new_id())}
        response = await self.client.post(f"/v1/commands/{name}", json=body, headers=headers)
        assert response.status_code == 200, (name, response.status_code, response.text)
        return response.json()

    async def events(self, user_id: UUID) -> list[Event]:
        async with self.services.session_factory() as session:
            return await EventRepository(session, user_id).list()


class Steps:
    """Checks that each step wrote exactly the expected events, with the right actor."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self.seen = 0

    async def expect(self, user_id: UUID, *events: tuple[str, ActorKind, str]) -> None:
        stored = await self.api.events(user_id)
        new = [(e.command, e.actor_kind, e.actor_id) for e in stored[self.seen :]]
        assert new == list(events)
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
