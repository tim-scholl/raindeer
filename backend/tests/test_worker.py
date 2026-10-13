"""The worker app registers the heartbeat as a periodic task and the cross-check job; the API's
queue app defers by name and runs nothing."""

import pytest
from procrastinate.testing import InMemoryConnector

from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.config import Settings
from raindeer.worker.app import create_queue_app, create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.tasks import HEARTBEAT_TASK

# Building the app doesn't connect; the pool opens in `open_async`.
SETTINGS = Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/raindeer")


def test_heartbeat_is_registered_as_periodic() -> None:
    app = create_worker_app(SETTINGS)

    assert HEARTBEAT_TASK in app.tasks
    periodic = list(app.periodic_registry.periodic_tasks.values())
    assert [(p.task.name, p.cron) for p in periodic] == [(HEARTBEAT_TASK, "* * * * *")]


def test_each_app_gets_its_own_tasks() -> None:
    first = create_worker_app(SETTINGS)
    second = create_worker_app(SETTINGS)

    assert first.tasks[HEARTBEAT_TASK] is not second.tasks[HEARTBEAT_TASK]


def test_the_crosscheck_runs_on_demand_only() -> None:
    app = create_worker_app(SETTINGS)

    assert CROSSCHECK_TASK in app.tasks
    assert CROSSCHECK_TASK not in [
        p.task.name for p in app.periodic_registry.periodic_tasks.values()
    ]


def test_the_queue_app_has_none_of_our_tasks() -> None:
    # Procrastinate's built-in tasks are always there.
    assert not [name for name in create_queue_app(SETTINGS).tasks if name.startswith("raindeer.")]


def test_the_crosscheck_is_retried() -> None:
    task = create_worker_app(SETTINGS).tasks[CROSSCHECK_TASK]

    assert task.retry_strategy is not None
    assert task.retry_strategy.max_attempts == 4


ARGS = {"user_id": "TEST-user"}


async def test_the_api_queue_opens_on_its_first_job_and_closes_once() -> None:
    app = create_queue_app(SETTINGS)
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        queue = ProcrastinateJobQueue(app, open_lazily=True)
        await queue.close()
        assert connector.states == []

        await queue.defer(CROSSCHECK_TASK, ARGS, lock="TEST-lock")
        await queue.defer(CROSSCHECK_TASK, ARGS, lock="TEST-lock")
        assert connector.states == ["open_async"]
        assert len(connector.jobs) == 1

        await queue.close()
        await queue.close()
        assert connector.states == ["open_async", "closed_async"]


class _FailsToOpenOnce(InMemoryConnector):
    def __init__(self) -> None:
        super().__init__()
        self.failures = 1

    async def open_async(self, pool: object = None) -> None:
        if self.failures:
            self.failures -= 1
            raise OSError("TEST: database unavailable")
        await super().open_async()


async def test_a_failed_open_is_tried_again_on_the_next_job() -> None:
    app = create_queue_app(SETTINGS)
    connector = _FailsToOpenOnce()

    with app.replace_connector(connector):
        queue = ProcrastinateJobQueue(app, open_lazily=True)
        with pytest.raises(OSError):
            await queue.defer(CROSSCHECK_TASK, ARGS, lock=None)
        await queue.defer(CROSSCHECK_TASK, ARGS, lock=None)

    assert len(connector.jobs) == 1
