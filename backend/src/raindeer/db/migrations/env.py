"""Alembic environment: runs migrations over the app's async engine (psycopg 3).

Tests pass `config.attributes["database_url"]` to migrate the test database; they keep their own
logging, so logging is configured only for the command line (`just migrate`).
"""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from raindeer.config import Settings, get_settings
from raindeer.db.engine import create_engine
from raindeer.db.models import Base, include_in_migrations
from raindeer.log import configure_logging

database_url = context.config.attributes.get("database_url")
if database_url is None:
    settings = get_settings()
    configure_logging(settings.log_level)
else:
    settings = Settings(database_url=database_url)

target_metadata = Base.metadata


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_name=include_in_migrations,
    )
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
