"""Test database: migrated once per session; each test runs in a transaction that is rolled back.

Tests that need the schema take the `session` fixture. They are skipped when
RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example).

Model calls never reach the network: every test runs in replay mode, and a request through a
real `httpx2` transport fails the test (ADR-0013).

Tests that read the reminder emails take the `mailpit` fixture: Mailpit's API, skipped when it
isn't reachable. `RAINDEER_TEST_MAILPIT_URL` points at its web port (default
http://localhost:8025, as in `just up`). CI sets `RAINDEER_REQUIRE_MAILPIT=1`, so an unreachable
Mailpit fails there instead of skipping the tests the phase depends on.
"""

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

import httpx
import httpx2
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import Settings, get_settings
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _refuse_network(transport: object, request: httpx2.Request) -> NoReturn:
    # `pytest.fail` raises a BaseException, so neither the SDK nor the client can swallow it.
    pytest.fail(
        f"{request.method} {request.url.path} would reach the network; answer it from a cassette "
        "(raindeer.llm.replay) or pass a fake transport"
    )


async def _refuse_network_async(transport: object, request: httpx2.Request) -> NoReturn:
    _refuse_network(transport, request)


@pytest.fixture(autouse=True)
def _llm_replay_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Replay mode, the recorded external aliases and no Langfuse keys for every test; real
    `httpx2` transports refuse to send.

    Transports passed in explicitly (`MockTransport` fakes, a replay transport) are left alone.
    """
    monkeypatch.setenv("RAINDEER_LLM_REPLAY_MODE", "replay")
    # The committed cassettes were recorded with only raindeer-ocr external; whatever `.env` says,
    # a client built from settings must redact as recorded, or its requests miss (ADR-0022).
    monkeypatch.setenv("RAINDEER_LLM_EXTERNAL_ALIASES", ",".join(sorted(RECORDED_EXTERNAL_ALIASES)))
    monkeypatch.delenv("RAINDEER_SYNTHETIC_DATA_ONLY", raising=False)
    # `just test` loads infra/compose/.env, which holds the local Langfuse keys: without these
    # lines a client built from settings would send spans there (ADR-0014). Tests that trace
    # use an in-memory exporter (tests/llm/llm_support.py). The SDK reads other LANGFUSE_*
    # variables too (sample rate, debug), so all of them go.
    for name in [n for n in os.environ if n.startswith("LANGFUSE_")]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("RAINDEER_LLM_TRACE_CONTENT", raising=False)
    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", _refuse_network)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", _refuse_network_async)
    # Settings cached before the variable was set would still say live.
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("RAINDEER_TEST_DATABASE_URL")
    if not url:
        pytest.skip("RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example)")
    # The schema tests downgrade this database, dropping every case-file table.
    name = urlsplit(url).path.lstrip("/")
    if not name.endswith("_test"):
        pytest.fail(f"RAINDEER_TEST_DATABASE_URL must name a *_test database, not {name!r}")
    return url


@pytest.fixture(scope="session")
def alembic_config(test_database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    # env.py migrates this database instead of RAINDEER_DATABASE_URL.
    config.attributes["database_url"] = test_database_url
    return config


@pytest.fixture(scope="session")
def migrated_database(test_database_url: str, alembic_config: Config) -> str:
    command.upgrade(alembic_config, "head")
    return test_database_url


@pytest.fixture
async def db_connection(migrated_database: str) -> AsyncIterator[AsyncConnection]:
    url = Settings(database_url=migrated_database).sqlalchemy_url
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                yield connection
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def session(db_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    session = AsyncSession(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
        # Nothing commits, so check the deferred foreign keys here: a test must not leave rows
        # that a commit would reject. Tests that expect a database error use begin_nested().
        await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    finally:
        await session.close()


@pytest.fixture
async def mailpit() -> str:
    """Mailpit's base URL, or skip (fail in CI) when it doesn't answer."""
    url = os.environ.get("RAINDEER_TEST_MAILPIT_URL") or "http://localhost:8025"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(f"{url}/api/v1/info")
        reachable = response.status_code == 200
    except httpx.HTTPError:
        reachable = False
    if not reachable:
        message = f"Mailpit is not reachable at {url} (just up)"
        if os.environ.get("RAINDEER_REQUIRE_MAILPIT") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return url
