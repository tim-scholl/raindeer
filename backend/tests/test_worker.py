"""The worker app registers the heartbeat as a periodic task and the cross-check job; the API's
queue app defers by name and runs nothing."""

from datetime import UTC, datetime

import pytest
from procrastinate.testing import InMemoryConnector

from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.commands._draft_text import DRAFT_TASK
from raindeer.commands._explanations import EXPLAIN_TASK
from raindeer.commands._intake import INTAKE_TASK
from raindeer.config import Settings
from raindeer.worker.app import create_queue_app, create_worker_app
from raindeer.worker.daily import DAILY_TASK
from raindeer.worker.queue import ProcrastinateJobLookup, ProcrastinateJobQueue
from raindeer.worker.reminders import SEND_TASK
from raindeer.worker.tasks import (
    DAILY_SCAN_TASK,
    DRAFT_RETRIES,
    EXPLAIN_RETRIES,
    HEARTBEAT_TASK,
    INTAKE_RETRIES,
    REMOVE_OLD_JOBS_TASK,
    SCAN_TASK,
    SWEEP_TASK,
    is_last_draft_attempt,
    is_last_explain_attempt,
    is_last_intake_attempt,
)

# Building the app doesn't connect; the pool opens in `open_async`.
SETTINGS = Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/raindeer")


def test_the_periodic_tasks() -> None:
    app = create_worker_app(SETTINGS)

    assert HEARTBEAT_TASK in app.tasks
    periodic = list(app.periodic_registry.periodic_tasks.values())
    assert sorted((p.task.name, p.cron) for p in periodic) == [
        # 00:30 UTC: 02:30 Helsinki in winter, 03:30 in summer; after midnight in Helsinki
        # either way, and before the 09:00 reminders (task 4.10).
        (DAILY_SCAN_TASK, "30 0 * * *"),
        (HEARTBEAT_TASK, "* * * * *"),
        (REMOVE_OLD_JOBS_TASK, "0 3 * * *"),
        (SCAN_TASK, "* * * * *"),
        (SWEEP_TASK, "*/5 * * * *"),
    ]


def test_the_intake_job_runs_on_demand_and_is_retried_for_about_an_hour() -> None:
    task = create_worker_app(SETTINGS).tasks[INTAKE_TASK]

    assert task.retry_strategy is not None
    waits: list[float | None] = []
    last: list[bool] = []
    for attempts in range(INTAKE_RETRIES + 1):
        job = task.configure().job.evolve(attempts=attempts)
        before = datetime.now(UTC)
        decision = task.retry_strategy.get_retry_decision(exception=Exception(), job=job)
        if decision is None or decision.retry_at is None:
            waits.append(None)
        else:
            waits.append((decision.retry_at - before).total_seconds())
        last.append(is_last_intake_attempt(attempts))
    # The run the queue retries no more is the one `run_intake` fails the document in.
    assert waits[-1] is None and None not in waits[:-1]
    assert last == [False] * INTAKE_RETRIES + [True]
    assert 50 * 60 <= sum(w for w in waits if w is not None) <= 70 * 60


def test_a_reminder_send_is_retried_for_about_15_minutes() -> None:
    # Then the notification waits, still scheduled, for the next scan (ADR-0019).
    task = create_worker_app(SETTINGS).tasks[SEND_TASK]

    assert task.retry_strategy is not None
    waits: list[float] = []
    for attempts in range(10):
        job = task.configure().job.evolve(attempts=attempts)
        before = datetime.now(UTC)
        decision = task.retry_strategy.get_retry_decision(exception=Exception(), job=job)
        if decision is None or decision.retry_at is None:
            break
        waits.append((decision.retry_at - before).total_seconds())
    assert 12 * 60 <= sum(waits) <= 18 * 60
    periodic = create_worker_app(SETTINGS).periodic_registry.periodic_tasks.values()
    assert SEND_TASK not in [p.task.name for p in periodic]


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


def test_the_daily_job_runs_per_user_on_demand_and_is_retried() -> None:
    # A run that fails for good is caught up by the next day's scan.
    app = create_worker_app(SETTINGS)

    assert DAILY_TASK not in [p.task.name for p in app.periodic_registry.periodic_tasks.values()]
    # The scan too: a lost run would wait a day.
    for name in (DAILY_SCAN_TASK, DAILY_TASK):
        strategy = app.tasks[name].retry_strategy
        assert strategy is not None
        assert strategy.max_attempts == 4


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


async def test_the_lookup_sees_waiting_and_running_jobs_by_their_lock() -> None:
    app = create_worker_app(SETTINGS)
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        async with app.open_async():
            queue = ProcrastinateJobQueue(app)
            lookup = ProcrastinateJobLookup(app)
            args = {"document_id": "TEST-document", "user_id": "TEST-user"}
            await queue.defer(INTAKE_TASK, args, lock="TEST-waiting")
            await queue.defer(INTAKE_TASK, args, lock="TEST-running")
            await queue.defer(INTAKE_TASK, args, lock="TEST-done")
            by_lock = {job["queueing_lock"]: job for job in connector.jobs.values()}
            by_lock["TEST-running"]["status"] = "doing"
            by_lock["TEST-done"]["status"] = "succeeded"

            assert await lookup.has_open_job("TEST-waiting")
            assert await lookup.has_open_job("TEST-running")
            assert not await lookup.has_open_job("TEST-done")
            assert not await lookup.has_open_job("TEST-other")


async def test_the_lookup_lists_a_tasks_running_jobs_by_their_lock() -> None:
    app = create_worker_app(SETTINGS)
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        async with app.open_async():
            queue = ProcrastinateJobQueue(app)
            args = {"notification_id": "TEST-notification", "user_id": "TEST-user"}
            for lock in ("TEST-waiting", "TEST-running", "TEST-done"):
                await queue.defer(SEND_TASK, args, lock=lock)
            await queue.defer(INTAKE_TASK, ARGS, lock="TEST-other-task")
            by_lock = {job["queueing_lock"]: job for job in connector.jobs.values()}
            by_lock["TEST-running"]["status"] = "doing"
            by_lock["TEST-done"]["status"] = "succeeded"
            by_lock["TEST-other-task"]["status"] = "doing"

            running = await ProcrastinateJobLookup(app).running_locks(SEND_TASK)

    assert running == frozenset({"TEST-running"})


async def test_a_dead_workers_intake_job_goes_back_in_the_queue() -> None:
    app = create_worker_app(SETTINGS)
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        async with app.open_async():
            queue = ProcrastinateJobQueue(app)
            args = {"document_id": "TEST-document", "user_id": "TEST-user"}
            for lock in ("TEST-dead", "TEST-alive"):
                await queue.defer(INTAKE_TASK, args, lock=lock)
            await queue.defer(CROSSCHECK_TASK, {"user_id": "TEST-user"}, lock="TEST-other")
            by_lock = {job["queueing_lock"]: job for job in connector.jobs.values()}
            alive = (await connector.register_worker_one())["worker_id"]
            # Procrastinate prunes a dead worker's row; its job keeps `doing` without a worker.
            for lock, worker in (("TEST-dead", None), ("TEST-alive", alive), ("TEST-other", None)):
                by_lock[lock] |= {"status": "doing", "worker_id": worker}

            retried = await ProcrastinateJobLookup(app).retry_stalled(INTAKE_TASK)

            assert retried == 1
            assert by_lock["TEST-dead"]["status"] == "todo"
            assert by_lock["TEST-dead"]["attempts"] == 1
            assert by_lock["TEST-alive"]["status"] == "doing"
            # Other tasks are left to themselves.
            assert by_lock["TEST-other"]["status"] == "doing"


def test_the_explainer_runs_on_demand_and_its_last_retry_records_the_failure() -> None:
    task = create_worker_app(SETTINGS).tasks[EXPLAIN_TASK]

    assert task.retry_strategy is not None
    assert EXPLAIN_TASK not in [
        p.task.name for p in create_worker_app(SETTINGS).periodic_registry.periodic_tasks.values()
    ]
    retried = []
    for attempts in range(EXPLAIN_RETRIES + 1):
        job = task.configure().job.evolve(attempts=attempts)
        decision = task.retry_strategy.get_retry_decision(exception=Exception(), job=job)
        retried.append(decision is not None)
        # The run the queue retries no more is the one `run_explanation` records as failed.
        assert is_last_explain_attempt(attempts) is (decision is None)
    assert retried == [True] * EXPLAIN_RETRIES + [False]


def test_the_drafter_runs_on_demand_and_its_last_retry_records_the_failure() -> None:
    task = create_worker_app(SETTINGS).tasks[DRAFT_TASK]

    assert task.retry_strategy is not None
    assert DRAFT_TASK not in [
        p.task.name for p in create_worker_app(SETTINGS).periodic_registry.periodic_tasks.values()
    ]
    retried = []
    for attempts in range(DRAFT_RETRIES + 1):
        job = task.configure().job.evolve(attempts=attempts)
        decision = task.retry_strategy.get_retry_decision(exception=Exception(), job=job)
        retried.append(decision is not None)
        # The run the queue retries no more is the one `run_draft_text` records as failed.
        assert is_last_draft_attempt(attempts) is (decision is None)
    assert retried == [True] * DRAFT_RETRIES + [False]
