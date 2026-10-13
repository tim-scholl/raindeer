"""The Procrastinate job queue commands defer through after commit (ADR-0015)."""

import asyncio
import contextlib
from collections.abc import Mapping

from procrastinate import App
from procrastinate.exceptions import AlreadyEnqueued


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
