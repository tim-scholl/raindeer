"""Test database: migrated once per session; each test runs in a transaction that is rolled back.

Tests that need the schema take the `session` fixture. They are skipped when
RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example).
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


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
