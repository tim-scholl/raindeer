"""The reminder job's commands (ADR-0019): `mark_notification_sent` and `cancel_notification`.

Only the system runs them, on a notification still scheduled; the result lists the notification,
and the cancel reason is a code that the job logs and nothing stores.
"""

from typing import Any
from uuid import UUID

import pytest
from command_support import NOW, read_events, read_notifications, register, seed_notification

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands.cancel_notification import CancelReason
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import NotificationStatus

JOB = Actor.system("reminders")
COMMANDS = ["mark_notification_sent", "cancel_notification"]


@pytest.fixture
async def user_id(services: CommandServices) -> UUID:
    return await register(services)


async def _run(
    services: CommandServices,
    user_id: UUID,
    name: str,
    input: dict[str, Any],
    actor: Actor = JOB,
) -> CommandResult:
    return await dispatch(
        services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )


def _input(name: str, notification_id: UUID) -> dict[str, Any]:
    if name == "cancel_notification":
        return {"notification_id": str(notification_id), "reason": "email_off"}
    return {"notification_id": str(notification_id)}


def test_the_cancel_reasons() -> None:
    assert {reason.value for reason in CancelReason} == {
        "object_closed",
        "email_off",
        "no_verified_address",
        "too_late",
        "email_rejected",
    }


async def test_marking_sent_records_the_time(services: CommandServices, user_id: UUID) -> None:
    notification = await seed_notification(services, user_id)

    result = await _run(services, user_id, "mark_notification_sent", _input("x", notification.id))

    (stored,) = await read_notifications(services, user_id)
    assert (stored.status, stored.sent_at, stored.updated_at) == (
        NotificationStatus.SENT,
        NOW,
        NOW,
    )
    assert stored.model_dump(
        exclude={"status", "sent_at", "updated_at"}
    ) == notification.model_dump(exclude={"status", "sent_at", "updated_at"})
    assert result.objects == (
        ResultRef(type=ObjectType.NOTIFICATION, id=notification.id, status="sent"),
    )
    event = (await read_events(services, user_id))[-1]
    assert (event.command, event.actor_kind, event.actor_id) == (
        "mark_notification_sent",
        ActorKind.SYSTEM,
        "reminders",
    )


@pytest.mark.parametrize("reason", list(CancelReason))
async def test_cancelling_keeps_it_unsent(
    services: CommandServices, user_id: UUID, reason: CancelReason
) -> None:
    notification = await seed_notification(services, user_id)
    input = {"notification_id": str(notification.id), "reason": reason.value}

    result = await _run(services, user_id, "cancel_notification", input)

    (stored,) = await read_notifications(services, user_id)
    assert (stored.status, stored.sent_at) == (NotificationStatus.CANCELLED, None)
    assert result.objects == (
        ResultRef(type=ObjectType.NOTIFICATION, id=notification.id, status="cancelled"),
    )


async def test_the_reason_is_not_stored(services: CommandServices, user_id: UUID) -> None:
    notification = await seed_notification(services, user_id)

    await _run(
        services, user_id, "cancel_notification", _input("cancel_notification", notification.id)
    )

    event = (await read_events(services, user_id))[-1]
    assert "email_off" not in event.model_dump_json()


async def test_an_unknown_reason_is_refused(services: CommandServices, user_id: UUID) -> None:
    notification = await seed_notification(services, user_id)
    input = {"notification_id": str(notification.id), "reason": "TEST-no-such-reason"}

    with pytest.raises(InvalidInputError):
        await _run(services, user_id, "cancel_notification", input)
    assert await read_notifications(services, user_id) == [notification]


@pytest.mark.parametrize("name", COMMANDS)
@pytest.mark.parametrize("status", [NotificationStatus.SENT, NotificationStatus.CANCELLED])
async def test_only_a_scheduled_notification_changes(
    services: CommandServices, user_id: UUID, name: str, status: NotificationStatus
) -> None:
    notification = await seed_notification(services, user_id, status=status)
    events = await read_events(services, user_id)

    with pytest.raises(TransitionNotAllowedError):
        await _run(services, user_id, name, _input(name, notification.id))
    assert await read_notifications(services, user_id) == [notification]
    assert await read_events(services, user_id) == events


@pytest.mark.parametrize("name", COMMANDS)
async def test_another_users_notification_is_not_found(
    services: CommandServices, user_id: UUID, name: str
) -> None:
    other = await register(services)
    notification = await seed_notification(services, other)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, user_id, name, _input(name, notification.id))
    assert await read_notifications(services, other) == [notification]


@pytest.mark.parametrize("name", COMMANDS)
@pytest.mark.parametrize("kind", [ActorKind.USER, ActorKind.AGENT])
async def test_only_the_system_runs_them(
    services: CommandServices, user_id: UUID, name: str, kind: ActorKind
) -> None:
    notification = await seed_notification(services, user_id)
    actor = Actor.user(user_id) if kind is ActorKind.USER else Actor.agent("test_agent")

    with pytest.raises(ActorNotPermittedError):
        await _run(services, user_id, name, _input(name, notification.id), actor)
    assert await read_notifications(services, user_id) == [notification]
