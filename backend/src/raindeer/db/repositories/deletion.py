"""Deleting everything one user owns (ADR-0009). Only `delete_account` calls this.

The tables come from the metadata: every table with a `user_id` column, so a new case table is
deleted without being listed here (tests/db/test_db_user_tables.py).
"""

from uuid import UUID

from sqlalchemy import MetaData, Table, delete
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models import Base

# User-owned tables deleted after the case tables, in this order: the case rows' deferred
# origin_event_id keys point at events, and the key goes last.
ACCOUNT_TABLES = frozenset({"events", "user_keys"})
_ACCOUNT_ORDER = ("events", "user_keys")


def case_tables(metadata: MetaData = Base.metadata) -> list[Table]:
    """The case tables, rows that reference others first (extractions before documents).

    Facts reference facts; one statement deletes them all, so the order within a table doesn't
    matter.
    """
    return [
        table
        for table in reversed(metadata.sorted_tables)
        if "user_id" in table.c and table.name not in ACCOUNT_TABLES
    ]


async def delete_user_rows(session: AsyncSession, user_id: UUID) -> None:
    """Delete the user's case rows, events and wrapped key; the `users` row stays.

    Deleting the events sets `users.origin_event_id` to NULL (ON DELETE SET NULL).
    """
    tables = [*case_tables(), *(Base.metadata.tables[name] for name in _ACCOUNT_ORDER)]
    for table in tables:
        await session.execute(delete(table).where(table.c.user_id == user_id))
