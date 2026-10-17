"""Reminders for deadlines (ADR-0019): tracking schedules them, dismissing and completing cancel
the ones not yet sent.

Each lead time still ahead gets one in-app and one email notification at 09:00 Helsinki, stored
in UTC; the dates here cross the October clock change.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_deadlines,
    read_events,
    read_findings,
    read_notifications,
    register,
    seed_deadline,
    update_notification,
)

from raindeer.commands._framework import Actor, CommandResult, CommandServices, dispatch
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import NotificationChannel
from raindeer.domain.models import Notification
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, NotificationStatus

LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("test_agent")
CHANNELS = (NotificationChannel.IN_APP, NotificationChannel.EMAIL)

# NOW is 29.9.2026 13:00 Helsinki. Due 30 days ahead, on 29.10.2026: 09:00 is 06:00 UTC before
# the clock change on 25.10.2026, 07:00 UTC after it.
IN_30_DAYS = date(2026, 10, 29)
REMINDERS_30 = [
    (14, datetime(2026, 10, 15, 6, 0, tzinfo=UTC)),
    (7, datetime(2026, 10, 22, 6, 0, tzinfo=UTC)),
    (3, datetime(2026, 10, 26, 7, 0, tzinfo=UTC)),
    (1, datetime(2026, 10, 28, 7, 0, tzinfo=UTC)),
]
# Due 5 days ahead, on 4.10.2026: the 14- and 7-day reminders have passed.
IN_5_DAYS = date(2026, 10, 4)
REMINDERS_5 = [
    (3, datetime(2026, 10, 1, 6, 0, tzinfo=UTC)),
    (1, datetime(2026, 10, 3, 6, 0, tzinfo=UTC)),
]


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, str],
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _deadline_input(deadline_id: UUID) -> dict[str, str]:
    return {"deadline_id": str(deadline_id)}


def _about(deadline_id: UUID) -> ObjectRef:
    return ObjectRef(type=ObjectType.DEADLINE, id=deadline_id)


def _ref(notification: Notification) -> ResultRef:
    return ResultRef(
        type=ObjectType.NOTIFICATION, id=notification.id, status=notification.status.value
    )


def _schedule(notifications: list[Notification]) -> list[tuple[object, ...]]:
    """What the user is reminded of and when, without the ids."""
    return [
        (n.object_ref, n.channel, n.lead_days, n.send_at, n.status, n.sent_at)
        for n in notifications
    ]


def _expected(deadline_id: UUID, reminders: list[tuple[int, datetime]]) -> list[tuple[object, ...]]:
    return [
        (_about(deadline_id), channel, lead_days, send_at, NotificationStatus.SCHEDULED, None)
        for lead_days, send_at in reminders
        for channel in CHANNELS
    ]


# --- Scheduling ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("due_date", "reminders"), [(IN_30_DAYS, REMINDERS_30), (IN_5_DAYS, REMINDERS_5)]
)
async def test_tracking_schedules_the_reminders_still_ahead(
    services: CommandServices, due_date: date, reminders: list[tuple[int, datetime]]
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=due_date)

    result = await _run(services, "track_deadline", user_id, _deadline_input(deadline.id))

    notifications = await read_notifications(services, user_id)
    assert _schedule(notifications) == _expected(deadline.id, reminders)
    assert len(notifications) == 2 * len(reminders)
    for notification in notifications:
        assert notification.origin_event_id == result.event_id
        assert notification.created_at == notification.updated_at == NOW
    assert result.objects[1:] == tuple(_ref(n) for n in notifications)


@pytest.mark.parametrize("days_ahead", [0, -3])
async def test_a_deadline_due_today_or_past_gets_no_reminders(
    services: CommandServices, days_ahead: int
) -> None:
    user_id = await register(services)
    due_date = NOW.date() + timedelta(days=days_ahead)
    deadline = await seed_deadline(services, user_id, due_date=due_date)

    result = await _run(services, "track_deadline", user_id, _deadline_input(deadline.id))

    assert await read_notifications(services, user_id) == []
    assert [ref.type for ref in result.objects] == [ObjectType.DEADLINE]


async def test_a_reminder_due_the_moment_of_tracking_is_kept(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=IN_30_DAYS)
    services.clock.value = REMINDERS_30[-1][1]  # type: ignore[attr-defined]

    await _run(services, "track_deadline", user_id, _deadline_input(deadline.id))

    expected = _expected(deadline.id, REMINDERS_30[-1:])
    assert _schedule(await read_notifications(services, user_id)) == expected


async def test_replaying_a_track_schedules_nothing_more(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=IN_30_DAYS)
    key = new_id()
    first = await _run(services, "track_deadline", user_id, _deadline_input(deadline.id), key=key)
    notifications = await read_notifications(services, user_id)

    again = await _run(services, "track_deadline", user_id, _deadline_input(deadline.id), key=key)

    assert again == first.evolve(replayed=True)
    assert await read_notifications(services, user_id) == notifications


async def test_another_users_reminders_are_left_alone(services: CommandServices) -> None:
    user_id = await register(services)
    other_id = await register(services)
    mine = await seed_deadline(services, user_id, due_date=IN_30_DAYS)
    theirs = await seed_deadline(services, other_id, due_date=IN_30_DAYS)
    await _run(services, "track_deadline", other_id, _deadline_input(theirs.id))
    stored = await read_notifications(services, other_id)

    await _run(services, "track_deadline", user_id, _deadline_input(mine.id))
    await _run(services, "dismiss_deadline", user_id, _deadline_input(mine.id))

    assert await read_notifications(services, other_id) == stored


# --- Cancelling ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "after"),
    [("dismiss_deadline", DeadlineStatus.DISMISSED), ("complete_deadline", DeadlineStatus.DONE)],
)
async def test_resolving_cancels_the_reminders_not_yet_sent(
    services: CommandServices, command: str, after: DeadlineStatus
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=IN_30_DAYS)
    other = await seed_deadline(services, user_id, due_date=IN_30_DAYS)
    await _run(services, "track_deadline", user_id, _deadline_input(deadline.id))
    await _run(services, "track_deadline", user_id, _deadline_input(other.id))
    ours = [
        n for n in await read_notifications(services, user_id) if n.object_ref.id == deadline.id
    ]
    theirs = [n for n in await read_notifications(services, user_id) if n.object_ref.id == other.id]
    # The 14-day reminder has gone out in the app.
    sent_at = REMINDERS_30[0][1]
    sent = ours[0].evolve(status=NotificationStatus.SENT, sent_at=sent_at, updated_at=sent_at)
    await update_notification(services, sent)
    services.clock.value = when = sent_at + timedelta(hours=1)  # type: ignore[attr-defined]

    result = await _run(services, command, user_id, _deadline_input(deadline.id))

    cancelled = [n.evolve(status=NotificationStatus.CANCELLED, updated_at=when) for n in ours[1:]]
    assert await read_notifications(services, user_id) == sorted(
        [sent, *cancelled, *theirs], key=lambda n: n.id
    )
    (stored, _) = await read_deadlines(services, user_id)
    assert stored.status is after
    assert result.objects[1:] == tuple(_ref(n) for n in cancelled)


async def test_resolving_a_deadline_without_reminders_cancels_nothing(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=IN_30_DAYS)

    result = await _run(services, "dismiss_deadline", user_id, _deadline_input(deadline.id))

    assert await read_notifications(services, user_id) == []
    assert [ref.type for ref in result.objects] == [ObjectType.DEADLINE]


# --- Agents ---------------------------------------------------------------------------------


async def test_an_agents_proposal_to_track_schedules_nothing_until_accepted(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, due_date=IN_30_DAYS)

    await _run(services, "track_deadline", user_id, _deadline_input(deadline.id), actor=AGENT)

    assert await read_notifications(services, user_id) == []
    (proposal,) = await read_findings(services, user_id)

    await _run(services, "accept_finding", user_id, {"finding_id": str(proposal.id)})

    notifications = await read_notifications(services, user_id)
    assert _schedule(notifications) == _expected(deadline.id, REMINDERS_30)
    # The agent's call and the user's: only the user's tracked the deadline.
    _, track = [e for e in await read_events(services, user_id) if e.command == "track_deadline"]
    assert (track.actor_kind, track.actor_id) == (ActorKind.USER, str(user_id))
    assert {n.origin_event_id for n in notifications} == {track.id}
