"""The intake sweeper's read across users (ADR-0015). Only `raindeer.worker.intake` calls this.

The one query here that isn't filtered by user: it reads ids, statuses and times only, never an
encrypted column.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models.case_file import DocumentRow
from raindeer.domain.statuses import DocumentStatus

# Per sweep; the rest wait for the next one.
SWEEP_BATCH: Final = 500


@dataclass(frozen=True, slots=True)
class PendingDocument:
    document_id: UUID
    user_id: UUID


async def pending_documents(
    session: AsyncSession, *, received_before: datetime, parsing_before: datetime
) -> list[PendingDocument]:
    """Documents still `received` since before `received_before`, or `parsing` since before
    `parsing_before`, by their last change, oldest first."""
    table = DocumentRow.__table__
    statement = (
        select(table.c.id, table.c.user_id)
        .where(
            or_(
                and_(
                    table.c.status == DocumentStatus.RECEIVED.value,
                    table.c.updated_at < received_before,
                ),
                and_(
                    table.c.status == DocumentStatus.PARSING.value,
                    table.c.updated_at < parsing_before,
                ),
            )
        )
        .order_by(table.c.updated_at, table.c.id)
        .limit(SWEEP_BATCH)
    )
    result = await session.execute(statement)
    return [PendingDocument(row.id, row.user_id) for row in result]
