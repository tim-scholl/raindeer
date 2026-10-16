"""Worker jobs a command asks for once it has committed (ADR-0015).

Commands only name a job and its arguments; the API and the worker plug in a Procrastinate
queue (`raindeer.worker.queue`), tests the in-memory one. Job arguments are ids only: the queue
stores them unencrypted and logs them when a job fails (task 0.5).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol


class JobQueue(Protocol):
    async def defer(self, task: str, args: Mapping[str, str], *, lock: str | None) -> None:
        """Queue `task` with `args`. While a job with the same `lock` waits in the queue, this
        is a no-op: that job will see what the caller committed."""
        ...


@dataclass(frozen=True, slots=True)
class DeferredJob:
    task: str
    args: Mapping[str, str]
    lock: str | None


class InMemoryJobQueue:
    """Records the jobs deferred, for tests; runs nothing."""

    def __init__(self) -> None:
        self.jobs: list[DeferredJob] = []

    async def defer(self, task: str, args: Mapping[str, str], *, lock: str | None) -> None:
        self.jobs.append(DeferredJob(task, MappingProxyType(dict(args)), lock))
