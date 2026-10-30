"""The API app as it runs, over HTTP with signed tokens, against the test database.

Unlike the unit tests, every command really commits (the routes read after commit, and account
deletion must really remove rows). Tokens are signed with a local key that a stub JWKS endpoint
serves. Afterwards the test's users are deleted by id and by subject.
"""

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from integration_support import KEY, TEST_MASTER_KEY
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk, signed_token
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import Settings
from raindeer.db.repositories.deletion import case_tables
from raindeer.dev.support import Api, SettableClock
from raindeer.domain.ids import new_id
from raindeer.storage.memory import InMemoryDocumentStore


@pytest.fixture
def stub() -> Iterator[JwksStub]:
    with jwks_server(public_jwk(KEY)) as stub:
        yield stub


@pytest.fixture
async def api(migrated_database: str, stub: JwksStub) -> AsyncIterator[Api]:
    settings = Settings(
        database_url=migrated_database,
        master_key=TEST_MASTER_KEY,
        oidc_issuer=ISSUER,
        oidc_jwks_url=stub.url,
    )
    app: FastAPI = create_app(settings)
    engine = create_async_engine(settings.sqlalchemy_url)
    services = CommandServices(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        key_provider=app.state.key_provider,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=SettableClock(),
        registry=registry,
    )
    # The app's lifespan builds the same services; ASGITransport doesn't run lifespans.
    app.dependency_overrides[get_command_services] = lambda: services
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        sub = f"TEST-{new_id()}"
        api = Api(client, services, sub, token=lambda: signed_token(KEY, sub=sub))
        try:
            yield api
        finally:
            await _delete_users(engine, api)
            await engine.dispose()


async def _delete_users(engine: AsyncEngine, api: Api) -> None:
    users = "SELECT id FROM users WHERE id = ANY(:ids) OR keycloak_sub = :sub"
    params = {"ids": api.user_ids, "sub": api.sub}
    async with engine.begin() as connection:
        # Rows that reference others first; deleting events nulls users.origin_event_id.
        tables = [table.name for table in case_tables()] + ["events", "user_keys"]
        for table in tables:
            await connection.execute(
                text(f"DELETE FROM {table} WHERE user_id IN ({users})"), params
            )
        await connection.execute(text(f"DELETE FROM users WHERE id IN ({users})"), params)
