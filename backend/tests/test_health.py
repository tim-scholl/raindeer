"""GET /health reports the database status: 200 when Postgres answers, 503 when it doesn't."""

import asyncio
import base64
import os
import time
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from raindeer.api.app import create_app
from raindeer.config import Settings

# Nothing listens on port 1, so connecting fails immediately.
UNREACHABLE_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
# The API doesn't start without a master key; base64 of 32 fixed test bytes.
TEST_MASTER_KEY = base64.b64encode(bytes(32)).decode()
# Nor without an issuer; no token is validated here, so it is never contacted.
TEST_ISSUER = "http://issuer.test/realms/raindeer"
# Nor without object storage (task 3.10). Given here, not inherited from a developer's .env, so
# the tests run the same in CI; the client never connects, nothing here stores a file.
TEST_S3 = {"s3_endpoint": "http://127.0.0.1:1", "s3_access_key": "test", "s3_secret_key": "test"}
# Nor without the model gateway, for the chat (task 7.13): tests replay, so a directory of
# recorded cassettes; no model is called here.
TEST_LLM = {
    "llm_base_url": "http://127.0.0.1:1",
    "llm_api_key": "sk-test-key-not-a-secret",
    "llm_replay_mode": "replay",
    "llm_cassettes": Path(__file__).resolve().parents[2] / "evals/fixtures/llm/agents/explain",
}


async def get_health(settings: Settings) -> httpx.Response:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/health")


async def test_health_ok_when_database_answers() -> None:
    test_database_url = os.environ.get("RAINDEER_TEST_DATABASE_URL")
    if not test_database_url:
        pytest.skip("RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example)")

    response = await get_health(
        Settings(
            database_url=test_database_url,
            master_key=TEST_MASTER_KEY,
            oidc_issuer=TEST_ISSUER,
            **TEST_S3,
            **TEST_LLM,
        )
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_503_when_database_is_down() -> None:
    started = time.monotonic()

    response = await get_health(
        Settings(
            database_url=UNREACHABLE_DATABASE_URL,
            master_key=TEST_MASTER_KEY,
            oidc_issuer=TEST_ISSUER,
            **TEST_S3,
            **TEST_LLM,
        )
    )

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable"}
    assert time.monotonic() - started < 5, "health check must fail fast, not hang"


async def test_health_503_when_database_accepts_but_never_answers() -> None:
    writers: list[asyncio.StreamWriter] = []

    async def swallow(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writers.append(writer)
        await reader.read()  # holds the connection open without ever replying

    server = await asyncio.start_server(swallow, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    settings = Settings(
        database_url=f"postgresql://raindeer:unused@127.0.0.1:{port}/raindeer",
        database_connect_timeout=1,
        master_key=TEST_MASTER_KEY,
        oidc_issuer=TEST_ISSUER,
        **TEST_S3,
        **TEST_LLM,
    )
    started = time.monotonic()

    try:
        response = await get_health(settings)
    finally:
        # The abandoned client socket stays open, and wait_closed() waits for every
        # connection, so close the server's side first.
        for writer in writers:
            writer.close()
        server.close()
        await server.wait_closed()

    assert response.status_code == 503
    assert time.monotonic() - started < 4, "health check must give up, not hang"


def test_settings_add_the_psycopg_driver_for_sqlalchemy() -> None:
    settings = Settings(database_url="postgresql://u:p@localhost:5432/db")

    assert settings.sqlalchemy_url.startswith("postgresql+psycopg://")
    assert settings.psycopg_conninfo == "postgresql://u:p@localhost:5432/db"


def test_settings_never_show_the_database_password() -> None:
    settings = Settings(database_url="postgresql://u:FAKEPW@localhost:5432/db")
    assert "FAKEPW" not in repr(settings)

    with pytest.raises(ValidationError) as error:
        Settings(database_url="postgresql+psycopg://u:FAKEPW@localhost:5432/db")
    assert "FAKEPW" not in str(error.value)
