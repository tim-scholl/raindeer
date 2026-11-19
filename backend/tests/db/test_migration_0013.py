"""Migration 0013 (task 9.5): an index on `users.origin_event_id`, so `delete_account`'s
`ON DELETE SET NULL` on each deleted event doesn't scan `users`. Downgraded and upgraded on the
test database."""

import psycopg
from alembic import command
from alembic.config import Config

INDEX = "ix_users_origin_event_id"


def _index_columns(database_url: str) -> list[str] | None:
    """The indexed columns of `ix_users_origin_event_id`, or None without the index."""
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT a.attname FROM pg_index i"
            " JOIN pg_class c ON c.oid = i.indexrelid"
            " JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)"
            " WHERE c.relname = %s",
            (INDEX,),
        ).fetchall()
    return [row[0] for row in rows] or None


def test_the_migration_downgrades_and_upgrades(
    migrated_database: str, alembic_config: Config
) -> None:
    upgraded = _index_columns(migrated_database)
    command.downgrade(alembic_config, "0012")
    try:
        downgraded = _index_columns(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")
    upgraded_again = _index_columns(migrated_database)

    assert upgraded == ["origin_event_id"]
    assert downgraded is None
    assert upgraded_again == ["origin_event_id"]
