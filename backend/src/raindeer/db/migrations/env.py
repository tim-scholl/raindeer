"""Alembic environment: runs migrations over the app's async engine (psycopg 3)."""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from raindeer.config import get_settings
from raindeer.db.engine import create_engine
from raindeer.log import configure_logging

settings = get_settings()
configure_logging(settings.log_level)

# No ORM models yet; phase 1 sets this to the declarative base's metadata for autogenerate.
target_metadata = None


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported; run `just migrate`.")

asyncio.run(run_async_migrations())
