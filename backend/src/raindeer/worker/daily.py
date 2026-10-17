"""The daily jobs (ADR-0018, ADR-0019). Procrastinate wiring is in `raindeer.worker.tasks`.

`scan_past_due` runs once a day, early in the morning in Helsinki: it puts a dead worker's jobs
back in the queue, then queues one `run_daily` job per user with a tracked deadline or an
active obligation past its date. Each job has the user's queueing lock, so a waiting one is
never doubled.

`run_daily` runs, as the system actor `daily`, `mark_deadlines_missed` and then
`advance_obligations` for one user, each in its own transaction under one correlation id; either
finds nothing to do when the other was the reason. A user deleted since the scan is skipped. A
run that fails for good is caught up by the next day's scan: both commands work from today's
date, not the scan's.

Unlike the reminder scan, this one doesn't skip users whose job is running: the job has a
queueing lock only, no run lock, so a twin queued next to a running or retried job waits its
turn and then finds nothing to do.
"""

from typing import Final, Protocol
from uuid import UUID

import structlog

from raindeer.commands._framework import (
    HELSINKI,
    Actor,
    CommandServices,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.commands.mark_deadlines_missed import MARK_DEADLINES_MISSED
from raindeer.db.repositories.daily import users_past_due
from raindeer.domain.ids import new_id

logger = structlog.get_logger(__name__)

DAILY_TASK: Final = "raindeer.worker.daily_for_user"
DAILY_JOB: Final = "daily"
# In this order: a deadline first, as on the timeline.
_COMMANDS: Final = (MARK_DEADLINES_MISSED, "advance_obligations")


def daily_lock(user_id: UUID) -> str:
    return f"daily:{user_id}"


class StalledJobs(Protocol):
    async def retry_stalled(self, task: str) -> int:
        """Put `task`'s jobs whose worker died back in the queue; returns how many."""
        ...


async def scan_past_due(services: CommandServices, jobs: StalledJobs) -> int:
    """Queue a daily job for each user with something past its date; returns how many were
    queued (a job still waiting makes that a no-op)."""
    stalled = await jobs.retry_stalled(DAILY_TASK)
    today = services.clock.now().astimezone(HELSINKI).date()
    async with services.session_factory() as session:
        user_ids = await users_past_due(session, today=today)
    for user_id in user_ids:
        await services.jobs.defer(DAILY_TASK, {"user_id": str(user_id)}, lock=daily_lock(user_id))
    logger.info("daily_scan", stalled=stalled, queued=len(user_ids))
    return len(user_ids)


async def run_daily(services: CommandServices, user_id: UUID) -> None:
    """Mark the user's deadlines missed and move their obligations on.

    Each run takes new idempotency keys: a rerun, or the next day's, must not replay an earlier
    one.
    """
    correlation_id = new_id()
    for name in _COMMANDS:
        try:
            await dispatch(
                services,
                name,
                {},
                actor=Actor.system(DAILY_JOB),
                user_id=user_id,
                idempotency_key=new_id(),
                correlation_id=correlation_id,
            )
        except ObjectNotFoundError:
            logger.info("daily_user_gone", user_id=str(user_id))
            return
