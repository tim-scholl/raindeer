"""The API app bound to the test database for the view endpoints.

Requests and seeding share the per-test connection (each in a savepoint), and everything is
rolled back afterwards. The principal is a test override; token validation is tested in
tests/security and tests/commands/test_commands_auth.py.
"""

import base64
from collections.abc import AsyncIterator, Callable
from uuid import UUID

import httpx
import httpx2
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from query_support import TEST_PROVIDER, FixedClock
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from raindeer.agents.chat import ChatModels
from raindeer.api.app import create_app
from raindeer.api.chat import get_chat_models
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import Settings
from raindeer.llm.client import LlmClient
from raindeer.storage.memory import InMemoryDocumentStore


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
async def services(
    db_connection: AsyncConnection, clock: FixedClock
) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    yield CommandServices(
        session_factory=factory,
        key_provider=TEST_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=clock,
        registry=registry,
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def app(services: CommandServices, migrated_database: str) -> FastAPI:
    settings = Settings(
        database_url=migrated_database,
        master_key=base64.b64encode(bytes(32)).decode(),
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    app = create_app(settings)
    app.dependency_overrides[get_command_services] = lambda: services
    # The lifespan, which builds the chat's model client, doesn't run here; a chat test sets
    # its own gateway (test_queries_chat.py).
    app.dependency_overrides[get_chat_models] = _no_models
    return app


def _no_models() -> ChatModels:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("this test makes no model calls: set get_chat_models to a gateway")

    llm = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=httpx2.MockTransport(refuse),
        max_retries=0,
    )
    return ChatModels(llm=llm, embedder=llm, reranker=llm)


@pytest.fixture
def sign_in(app: FastAPI) -> Callable[[UUID], None]:
    def sign_in(user_id: UUID) -> None:
        app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)

    return sign_in


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
