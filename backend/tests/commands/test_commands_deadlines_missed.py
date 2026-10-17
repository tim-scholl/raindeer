"""mark_deadlines_missed: the daily job marks the user's tracked deadlines past their date as
missed (system only, ADR-0018).

The deadline is due 23.10.2026 (`seed_deadline`). Helsinki is UTC+3 until the clock change on
25.10.2026, so its 24.10 begins at 21:00 UTC on the 23rd.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_deadlines,
    read_events,
    read_findings,
    read_notifications,
    register,
    seed_deadline,
    seed_finding,
    update_notification,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, DeadlineFoundPayload
from raindeer.domain.ids import new_id
from raindeer.domain.models import Deadline, Finding, Notification
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FindingStatus, NotificationStatus

JOB = Actor.system("daily")
DUE = date(2026, 10, 23)
# 23.10.2026 23:59 Helsinki: still the due date.
LAST_MINUTE = datetime(2026, 10, 23, 20, 59, tzinfo=UTC)
# 24.10.2026 00:00 Helsinki, still the 23rd in UTC: the day after.
DAY_AFTER = datetime(2026, 10, 23, 21, 0, tzinfo=UTC)
_P, _T, _X, _D, _M = (
    DeadlineStatus.PROPOSED,
    DeadlineStatus.TRACKED,
    DeadlineStatus.DISMISSED,
    DeadlineStatus.DONE,
    DeadlineStatus.MISSED,
)
_CANCELLED = NotificationStatus.CANCELLED


async def _run(
    services: CommandServices,
    user_id: UUID,
    *,
    actor: Actor = JOB,
    input: dict[str, Any] | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        "mark_deadlines_missed",
        input if input is not None else {},
        actor=actor,
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


async def _as_user(services: CommandServices, user_id: UUID, command: str, deadline: UUID) -> None:
    await dispatch(
        services,
        command,
        {"deadline_id": str(deadline)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


def _set_clock(services: CommandServices, value: datetime) -> None:
    services.clock.value = value  # type: ignore[attr-defined]


def _about(deadline_id: UUID) -> ObjectRef:
    return ObjectRef(type=ObjectType.DEADLINE, id=deadline_id)


def _deadline_ref(deadline: Deadline) -> ResultRef:
    return ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status=deadline.status.value)


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


def _notification_ref(notification: Notification) -> ResultRef:
    return ResultRef(
        type=ObjectType.NOTIFICATION, id=notification.id, status=notification.status.value
    )


def _proposal(command: str, deadline_id: UUID) -> AgentProposalPayload:
    return AgentProposalPayload(
        agent="test_agent", command=command, input={"deadline_id": str(deadline_id)}
    )


def _found(deadline_id: UUID) -> DeadlineFoundPayload:
    return DeadlineFoundPayload(deadline=_about(deadline_id), due_date=DUE)


# --- Which deadlines ------------------------------------------------------------------------


async def test_a_tracked_deadline_is_missed_the_day_after_its_date(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, _T)
    _set_clock(services, LAST_MINUTE)

    on_the_day = await _run(services, user_id)

    assert on_the_day.objects == ()
    assert await read_deadlines(services, user_id) == [deadline]

    _set_clock(services, DAY_AFTER)
    result = await _run(services, user_id)

    # Only the status and the time change: the date and its rule stay as computed.
    missed = deadline.evolve(status=_M, updated_at=DAY_AFTER)
    assert await read_deadlines(services, user_id) == [missed]
    assert result.objects == (_deadline_ref(missed),)


async def test_only_tracked_deadlines_past_their_date_are_missed(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    other_id = await register(services)
    # A proposed one stays proposed: the system doesn't decide for the user (ADR-0018).
    untouched = [
        await seed_deadline(services, user_id, status, date(2026, 10, 1))
        for status in (_P, _X, _D, _M)
    ]
    untouched += [
        await seed_deadline(services, user_id, _T, date(2026, 10, 24)),
        await seed_deadline(services, user_id, _T, date(2026, 11, 2)),
    ]
    past = [
        await seed_deadline(services, user_id, _T, date(2026, 10, 1)),
        await seed_deadline(services, user_id, _T, DUE),
    ]
    foreign = await seed_deadline(services, other_id, _T, date(2026, 10, 1))
    _set_clock(services, DAY_AFTER)

    result = await _run(services, user_id)

    missed = [d.evolve(status=_M, updated_at=DAY_AFTER) for d in past]
    stored = await read_deadlines(services, user_id)
    assert sorted(stored, key=lambda d: d.id) == sorted([*untouched, *missed], key=lambda d: d.id)
    assert result.objects == tuple(_deadline_ref(d) for d in sorted(missed, key=lambda d: d.id))
    assert await read_deadlines(services, other_id) == [foreign]


# --- Reminders and the inbox ----------------------------------------------------------------


async def test_the_reminders_not_yet_sent_are_cancelled(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    await _as_user(services, user_id, "track_deadline", deadline.id)
    scheduled = await read_notifications(services, user_id)
    assert len(scheduled) == 8
    # The 14- and 7-day reminders went out; the worker never got to the others.
    for notification in scheduled:
        if notification.lead_days >= 7:
            sent = notification.evolve(status=NotificationStatus.SENT, sent_at=notification.send_at)
            await update_notification(services, sent)
    _set_clock(services, DAY_AFTER)

    result = await _run(services, user_id)

    notifications = await read_notifications(services, user_id)
    statuses = {(n.lead_days, n.channel): n.status for n in notifications}
    assert sorted(statuses.items()) == sorted(
        ((n.lead_days, n.channel), NotificationStatus.SENT if n.lead_days >= 7 else _CANCELLED)
        for n in scheduled
    )
    cancelled = [n for n in notifications if n.status is _CANCELLED]
    assert {n.updated_at for n in cancelled} == {DAY_AFTER}
    (missed,) = await read_deadlines(services, user_id)
    assert result.objects == (_deadline_ref(missed), *(_notification_ref(n) for n in cancelled))


async def test_the_deadlines_findings_leave_the_inbox(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, _T)
    other = await seed_deadline(services, user_id, _T, date(2026, 11, 2))
    about = [_about(deadline.id)]
    # Nothing here asks for marking it missed, so each open one is dismissed.
    open_ones = [
        await seed_finding(services, user_id, _found(deadline.id), related=about),
        await seed_finding(
            services, user_id, _proposal("dismiss_deadline", deadline.id), related=about
        ),
        await seed_finding(
            services, user_id, _proposal("track_deadline", deadline.id), related=about
        ),
    ]
    untouched = [
        await seed_finding(
            services, user_id, _found(deadline.id), related=about, status=FindingStatus.ACCEPTED
        ),
        await seed_finding(services, user_id, _proposal("note", deadline.id), related=about),
        await seed_finding(
            services, user_id, _proposal("dismiss_deadline", other.id), related=[_about(other.id)]
        ),
        await seed_finding(services, user_id, _found(other.id), related=[_about(other.id)]),
    ]
    _set_clock(services, DAY_AFTER)

    result = await _run(services, user_id)

    dismissed = [f.evolve(status=FindingStatus.DISMISSED, updated_at=DAY_AFTER) for f in open_ones]
    assert await read_findings(services, user_id) == [*dismissed, *untouched]
    missed, unchanged = await read_deadlines(services, user_id)
    assert unchanged == other
    assert result.objects == (_deadline_ref(missed), *(_finding_ref(f) for f in dismissed))


async def test_a_missed_deadline_can_still_be_completed(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    await _as_user(services, user_id, "track_deadline", deadline.id)
    _set_clock(services, DAY_AFTER)
    await _run(services, user_id)

    await _as_user(services, user_id, "complete_deadline", deadline.id)

    (done,) = await read_deadlines(services, user_id)
    assert done.status is _D
    # Nothing is scheduled again for a date that has gone.
    statuses = {n.status for n in await read_notifications(services, user_id)}
    assert statuses == {_CANCELLED}


# --- Events, replay, actors and input -------------------------------------------------------


async def test_writes_one_system_event(services: CommandServices) -> None:
    user_id = await register(services)
    await seed_deadline(services, user_id, _T)
    _set_clock(services, DAY_AFTER)

    result = await _run(services, user_id)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", "mark_deadlines_missed"]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.SYSTEM, "daily")


async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await seed_deadline(services, user_id, _T)
    _set_clock(services, DAY_AFTER)
    key = new_id()
    first = await _run(services, user_id, key=key)

    again = await _run(services, user_id, key=key)

    assert again == first.evolve(replayed=True)
    assert [e.command for e in await read_events(services, user_id)] == [
        "register_user",
        "mark_deadlines_missed",
    ]


async def test_a_second_run_changes_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    await seed_deadline(services, user_id, _T)
    _set_clock(services, DAY_AFTER)
    await _run(services, user_id)
    deadlines = await read_deadlines(services, user_id)

    again = await _run(services, user_id)

    assert again.objects == ()
    assert await read_deadlines(services, user_id) == deadlines


@pytest.mark.parametrize("actor", ["user", "agent"])
async def test_only_the_system_marks_deadlines_missed(
    services: CommandServices, actor: str
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, _T)
    _set_clock(services, DAY_AFTER)
    caller = Actor.user(user_id) if actor == "user" else Actor.agent("test_agent")

    with pytest.raises(ActorNotPermittedError):
        await _run(services, user_id, actor=caller)

    assert await read_deadlines(services, user_id) == [deadline]
    assert await read_findings(services, user_id) == []


async def test_the_command_takes_no_input(services: CommandServices) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await _run(services, user_id, input={"today": "2026-10-24"})
