"""Database errors never carry statement parameters, which uvicorn would log (AGENTS rule 6)."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from raindeer.config import Settings
from raindeer.db.engine import create_engine

SENTINEL = "TEST-sentinel-e2p5"


async def test_integrity_error_hides_parameters(migrated_database: str) -> None:
    engine = create_engine(Settings(database_url=migrated_database))
    try:
        async with engine.connect() as connection:
            # user_id has no users row, so the insert fails on the foreign key.
            with pytest.raises(IntegrityError) as caught:
                await connection.execute(
                    text(
                        "INSERT INTO user_keys (user_id, wrapped_dek, key_version) "
                        "VALUES (:user_id, :wrapped, 1)"
                    ),
                    {"user_id": uuid4(), "wrapped": SENTINEL.encode()},
                )
            await connection.rollback()
    finally:
        await engine.dispose()

    assert SENTINEL not in str(caught.value)
    assert "hidden due to hide_parameters" in str(caught.value)
