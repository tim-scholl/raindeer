"""User-owned tables, read from the SQLAlchemy metadata rather than listed by hand.

A table belongs to a user exactly when it has a `user_id` column. Export and deletion must cover
every such table, so a new one fails the coverage tests until both handle it.
"""

from sqlalchemy import MetaData

from raindeer.db.repositories.deletion import ACCOUNT_TABLES, case_tables
from raindeer.queries.export import EXPORTED_TABLES

# The wrapped data key is key material, not case-file content: never exported (ADR-0009).
NOT_EXPORTED = frozenset({"user_keys"})


def user_owned_tables(metadata: MetaData) -> set[str]:
    return {table.name for table in metadata.sorted_tables if "user_id" in table.c}


def missing_from_export(metadata: MetaData) -> set[str]:
    return user_owned_tables(metadata) - EXPORTED_TABLES - NOT_EXPORTED


def missing_from_deletion(metadata: MetaData) -> set[str]:
    deleted = {table.name for table in case_tables(metadata)} | ACCOUNT_TABLES
    return user_owned_tables(metadata) - deleted
