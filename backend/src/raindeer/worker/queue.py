"""The Procrastinate job queue commands defer through after commit (ADR-0015)."""

import asyncio
import contextlib
from collections.abc import Mapping

from procrastinate import App
from procrastinate.exceptions import AlreadyEnqueued, UniqueViolation


class ProcrastinateJobQueue:
    """A `JobQueue` over a Procrastinate app.

    The worker passes its app, which it has opened. The API passes `open_lazily=True`:
    Procrastinate's pool waits for the database when it opens, and the API has to start without
    it (`/health` reports it), so the app opens on the first job and `close` closes it.
    """

    def __init__(self, app: App, *, open_lazily: bool = False) -> None:
        self._app = app
        self._open_lazily = open_lazily
        self._opened = False
        self._opening = asyncio.Lock()

    async def defer(self, task: str, args: Mapping[str, str], *, lock: str | None) -> None:
        await self._open()
        # A job with this lock still waiting will see what the caller committed.
        with contextlib.suppress(AlreadyEnqueued):
            await self._app.configure_task(task, queueing_lock=lock).defer_async(**args)

    async def close(self) -> None:
        if self._opened:
            await self._app.close_async()
            self._opened = False

    async def _open(self) -> None:
        if not self._open_lazily or self._opened:
            return
        async with self._opening:
            if not self._opened:
                await self._app.open_async()
                self._opened = True


class ProcrastinateJobLookup:
    """A `JobLookup` (`raindeer.worker.intake`) over the worker's opened app."""

    def __init__(self, app: App) -> None:
        self._app = app

    async def has_open_job(self, lock: str) -> bool:
        for status in ("todo", "doing"):
            jobs = await self._app.job_manager.list_jobs_async(queueing_lock=lock, status=status)
            if any(True for _ in jobs):
                return True
        return False

    async def running_locks(self, task: str) -> frozenset[str]:
        """The queueing locks of `task`'s jobs running now, in one read."""
        jobs = await self._app.job_manager.list_jobs_async(task=task, status="doing")
        return frozenset(job.queueing_lock for job in jobs if job.queueing_lock is not None)

    async def retry_stalled(self, task: str) -> int:
        """Put `task`'s jobs whose worker died (no heartbeat) back in the queue.

        Procrastinate only deletes a dead worker's row; its jobs stay `doing` for good.
        """
        retried = 0
        manager = self._app.job_manager
        for job in await manager.get_stalled_jobs(task_name=task):
            try:
                await manager.retry_job(job)
            except UniqueViolation:
                # A job with the same queueing lock is already waiting; that one carries on.
                continue
            retried += 1
        return retried
