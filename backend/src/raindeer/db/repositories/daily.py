"""The daily scan's read across users (ADR-0018, ADR-0019). Only `raindeer.worker.daily` calls
this.

Like the intake sweeper's read, it isn't filtered by user: it reads ids, statuses and dates only,
never an encrypted column.
"""

from datetime import date
from uuid import UUID

from sqlalchemy import select, union
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models.case_file import DeadlineRow, ObligationRow
from raindeer.domain.statuses import DeadlineStatus, ObligationStatus


async def users_past_due(session: AsyncSession, *, today: date) -> list[UUID]:
    """Users with a tracked deadline due before `today` or an active obligation whose next due
    date is before it, each once, in id order."""
    deadlines = DeadlineRow.__table__
    obligations = ObligationRow.__table__
    statement = union(
        select(deadlines.c.user_id).where(
            deadlines.c.status == DeadlineStatus.TRACKED.value,
            deadlines.c.due_date < today,
        ),
        select(obligations.c.user_id).where(
            obligations.c.status == ObligationStatus.ACTIVE.value,
            obligations.c.next_due < today,
        ),
    ).order_by("user_id")
    result = await session.execute(statement)
    return list(result.scalars())
