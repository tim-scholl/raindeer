"""The daily jobs (`raindeer.worker.daily`, ADR-0018, ADR-0019): the scan queues one job per user
with a tracked deadline or an active obligation past its date; the job marks the deadlines
missed and moves the obligations on.

The jobs are called directly with an injected clock. The Procrastinate wiring is in
tests/test_worker.py. 16.10.2026 05:00 UTC is 08:00 Helsinki; the obligation (`seed_obligation`)
is due 15.10.2026, monthly on the 15th, and the deadline (`seed_deadline`) 23.10.2026.
"""

from datetime import UTC, date, datetime
from uuid import UUID

from command_support import (
    read_deadlines,
    read_events,
    read_notifications,
    read_obligations,
    register,
    seed_deadline,
    seed_obligation,
)

from raindeer.commands._framework import Actor, CommandServices, InMemoryJobQueue, dispatch
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import DeadlineStatus, NotificationStatus, ObligationStatus
from raindeer.worker.daily import DAILY_TASK, daily_lock, run_daily, scan_past_due

# 24.10.2026 08:00 Helsinki: the day after the deadline, and the obligation's 15.10 has passed.
DAY_AFTER = datetime(2026, 10, 24, 5, 0, tzinfo=UTC)
# 15.10.2026 08:00 Helsinki: the obligation is due today.
ON_THE_DAY = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
_T = DeadlineStatus.TRACKED


class _Stalled:
    """`StalledJobs` that records the tasks it was asked about."""

    def __init__(self) -> None:
        self.tasks: list[str] = []

    async def retry_stalled(self, task: str) -> int:
        self.tasks.append(task)
        return 0


def _queue(services: CommandServices) -> InMemoryJobQueue:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return services.jobs


def _set_clock(services: CommandServices, value: datetime) -> None:
    services.clock.value = value  # type: ignore[attr-defined]


async def _queued_users(services: CommandServices) -> list[UUID]:
    """One scan; the users it queued a job for, after checking each job's lock."""
    queue = _queue(services)
    queue.jobs.clear()
    stalled = _Stalled()
    queued = await scan_past_due(services, stalled)
    assert stalled.tasks == [DAILY_TASK]
    assert queued == len(queue.jobs)
    users = []
    for job in queue.jobs:
        assert job.task == DAILY_TASK
        assert dict(job.args).keys() == {"user_id"}
        user_id = UUID(job.args["user_id"])
        assert job.lock == daily_lock(user_id)
        users.append(user_id)
    return users


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


# --- The scan -------------------------------------------------------------------------------


async def test_the_scan_queues_each_user_with_something_past_its_date_once(
    services: CommandServices,
) -> None:
    deadline_only = await register(services)
    await seed_deadline(services, deadline_only, _T)
    obligation_only = await register(services)
    await seed_obligation(services, obligation_only)
    both = await register(services)
    await seed_deadline(services, both, _T)
    await seed_deadline(services, both, _T, date(2026, 10, 1))
    await seed_obligation(services, both)
    await seed_obligation(services, both, next_due=date(2026, 10, 20))
    _set_clock(services, DAY_AFTER)

    users = await _queued_users(services)

    assert sorted(users) == sorted([deadline_only, obligation_only, both])


async def test_the_scan_leaves_users_with_nothing_past_its_date(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    # Due today, not tracked, not active, or no next date.
    await seed_deadline(services, user_id, _T, date(2026, 10, 24))
    for status in (DeadlineStatus.PROPOSED, DeadlineStatus.DISMISSED, DeadlineStatus.DONE):
        await seed_deadline(services, user_id, status)
    await seed_deadline(services, user_id, DeadlineStatus.MISSED)
    await seed_obligation(services, user_id, next_due=date(2026, 10, 24))
    await seed_obligation(services, user_id, ObligationStatus.ENDED)
    _set_clock(services, DAY_AFTER)

    assert await _queued_users(services) == []
    assert await _commands(services, user_id) == ["register_user"]


async def test_the_scan_counts_today_in_helsinki(services: CommandServices) -> None:
    user_id = await register(services)
    await seed_obligation(services, user_id)
    # 15.10.2026 23:59 Helsinki: still the due date.
    _set_clock(services, datetime(2026, 10, 15, 20, 59, tzinfo=UTC))
    assert await _queued_users(services) == []

    # 16.10.2026 00:00 Helsinki, still the 15th in UTC.
    _set_clock(services, datetime(2026, 10, 15, 21, 0, tzinfo=UTC))
    assert await _queued_users(services) == [user_id]


# --- The job --------------------------------------------------------------------------------


async def test_the_job_marks_deadlines_missed_and_moves_obligations_on(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    await dispatch(
        services,
        "track_deadline",
        {"deadline_id": str(deadline.id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    obligation = await seed_obligation(services, user_id)
    _set_clock(services, DAY_AFTER)
    (queued,) = await _queued_users(services)

    await run_daily(services, queued)

    (missed,) = await read_deadlines(services, user_id)
    assert missed.status is DeadlineStatus.MISSED
    (advanced,) = await read_obligations(services, user_id)
    assert advanced.next_due == date(2026, 11, 15)
    # The deadline's reminders not sent are cancelled; November's are scheduled at 09:00
    # Helsinki, after the clock change.
    notifications = await read_notifications(services, user_id)
    scheduled = [n for n in notifications if n.status is NotificationStatus.SCHEDULED]
    assert {n.object_ref.id for n in scheduled} == {obligation.id}
    assert sorted({(n.lead_days, n.send_at) for n in scheduled}) == [
        (1, datetime(2026, 11, 14, 7, 0, tzinfo=UTC)),
        (3, datetime(2026, 11, 12, 7, 0, tzinfo=UTC)),
        (7, datetime(2026, 11, 8, 7, 0, tzinfo=UTC)),
        (14, datetime(2026, 11, 1, 7, 0, tzinfo=UTC)),
    ]
    assert len(scheduled) == 8
    cancelled = [n for n in notifications if n.status is NotificationStatus.CANCELLED]
    assert {n.object_ref.id for n in cancelled} == {deadline.id}
    events = await read_events(services, user_id)
    assert [e.command for e in events] == [
        "register_user",
        "track_deadline",
        "mark_deadlines_missed",
        "advance_obligations",
    ]
    assert {(e.actor_kind, e.actor_id) for e in events[2:]} == {(ActorKind.SYSTEM, "daily")}
    # One run, one correlation id.
    assert events[2].correlation_id == events[3].correlation_id != events[1].correlation_id


async def test_after_the_job_the_scan_finds_nothing_and_a_rerun_changes_nothing(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await seed_deadline(services, user_id, _T)
    await seed_obligation(services, user_id)
    _set_clock(services, DAY_AFTER)
    await run_daily(services, user_id)
    deadlines = await read_deadlines(services, user_id)
    obligations = await read_obligations(services, user_id)
    notifications = await read_notifications(services, user_id)

    assert await _queued_users(services) == []
    # A job queued twice: the second run finds nothing to do.
    await run_daily(services, user_id)

    assert await read_deadlines(services, user_id) == deadlines
    assert await read_obligations(services, user_id) == obligations
    assert await read_notifications(services, user_id) == notifications


async def test_an_obligation_due_today_waits_for_tomorrow(services: CommandServices) -> None:
    user_id = await register(services)
    obligation = await seed_obligation(services, user_id)
    _set_clock(services, ON_THE_DAY)

    await run_daily(services, user_id)

    assert await read_obligations(services, user_id) == [obligation]


async def test_a_deleted_user_is_skipped(services: CommandServices) -> None:
    user_id = await register(services)
    await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    events = await read_events(services, user_id)

    await run_daily(services, user_id)

    assert await read_events(services, user_id) == events
