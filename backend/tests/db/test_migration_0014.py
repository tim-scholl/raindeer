"""Migration 0014 (task 13.1): `documents.attention_dismissed_at`, a nullable plaintext
timestamp. Downgraded and upgraded on the test database."""

import psycopg
from alembic import command
from alembic.config import Config


def _column(database_url: str) -> tuple[str, str] | None:
    """(data type, nullable) of the column, or None without it."""
    with psycopg.connect(database_url) as connection:
        row = connection.execute(
            "SELECT data_type, is_nullable FROM information_schema.columns"
            " WHERE table_name = 'documents' AND column_name = 'attention_dismissed_at'"
        ).fetchone()
    return None if row is None else (row[0], row[1])


def test_the_migration_downgrades_and_upgrades(
    migrated_database: str, alembic_config: Config
) -> None:
    upgraded = _column(migrated_database)
    command.downgrade(alembic_config, "0013")
    try:
        downgraded = _column(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")
    upgraded_again = _column(migrated_database)

    assert upgraded == ("timestamp with time zone", "YES")
    assert downgraded is None
    assert upgraded_again == ("timestamp with time zone", "YES")
