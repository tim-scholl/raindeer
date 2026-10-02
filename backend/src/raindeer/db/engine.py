"""Async SQLAlchemy engine and session factory (psycopg 3 driver)."""

import asyncio

import structlog
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from raindeer.config import Settings

logger = structlog.get_logger(__name__)


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.sqlalchemy_url,
        pool_pre_ping=True,
        # Errors would otherwise quote statement parameters (ciphertexts, wrapped keys,
        # subjects) and end up in logged tracebacks (AGENTS rule 6).
        hide_parameters=True,
        connect_args={"connect_timeout": settings.database_connect_timeout},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # Objects stay usable after commit; commands return them to the caller (ADR-0008).
    return async_sessionmaker(engine, expire_on_commit=False)


async def database_is_reachable(engine: AsyncEngine, timeout: float) -> bool:
    """True if Postgres answers a trivial query within `timeout` seconds. The error is
    logged, not raised: callers report a status, and error text doesn't belong in a
    response."""
    try:
        # connect_timeout covers only opening a connection; this also bounds a hung server
        # or a wait for a free pool slot.
        async with asyncio.timeout(timeout), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as error:  # OSError includes TimeoutError
        logger.warning("database_unreachable", error_type=type(error).__name__)
        return False
    return True
