"""The reminder scan's read across users (ADR-0019). Only `raindeer.worker.reminders` calls this.

Like the intake sweeper's read, it isn't filtered by user: it reads ids, statuses and times only;
the notifications table has no encrypted column.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models.case_file import NotificationRow
from raindeer.domain.kinds import NotificationChannel
from raindeer.domain.statuses import NotificationStatus

# Per scan; the rest wait for the next one, a minute later.
SCAN_BATCH: Final = 500


@dataclass(frozen=True, slots=True)
class DueNotification:
    notification_id: UUID
    user_id: UUID


async def due_notifications(session: AsyncSession, *, now: datetime) -> list[DueNotification]:
    """Notifications still `scheduled` whose send time is `now` or earlier: in-app ones first,
    then oldest first. Emails stuck behind an unavailable Keycloak or mail server can fill a
    batch; they must not hold back the in-app reminders (ADR-0019)."""
    table = NotificationRow.__table__
    email_last = case((table.c.channel == NotificationChannel.IN_APP.value, 0), else_=1)
    statement = (
        select(table.c.id, table.c.user_id)
        .where(
            table.c.status == NotificationStatus.SCHEDULED.value,
            table.c.send_at <= now,
        )
        .order_by(email_last, table.c.send_at, table.c.id)
        .limit(SCAN_BATCH)
    )
    result = await session.execute(statement)
    return [DueNotification(row.id, row.user_id) for row in result]
