"""cancel_notification: the reminder job gives up on one reminder (system only, ADR-0019).

The reason is a code the job logs; nothing stores it (the event holds the result only). Only a
scheduled notification can be cancelled.
"""

from collections.abc import Sequence
from enum import StrEnum
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._reminders import load_notification, notification_ref
from raindeer.db.repositories import NotificationRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import NOTIFICATION_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import NotificationStatus


class CancelReason(StrEnum):
    # The deadline is no longer tracked, the obligation ended or moved on, or the object is gone.
    OBJECT_CLOSED = "object_closed"
    # Email only: the user turned email reminders off.
    EMAIL_OFF = "email_off"
    # Email only: Keycloak has no verified address for the user.
    NO_VERIFIED_ADDRESS = "no_verified_address"
    # Email only: the due date has come by the time the job runs.
    TOO_LATE = "too_late"
    # Email only: the mail server refused the message for good.
    EMAIL_REJECTED = "email_rejected"


class CancelNotification(CommandInput):
    notification_id: UUID
    reason: CancelReason


@command("cancel_notification", input=CancelNotification, actors={ActorKind.SYSTEM})
async def cancel_notification(
    ctx: CommandContext, input: CancelNotification
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    notification = await load_notification(ctx, input.notification_id)
    cancelled = notification.evolve(
        status=NOTIFICATION_LIFECYCLE.transition(notification.status, NotificationStatus.CANCELLED),
        updated_at=touched_at(ctx, notification),
    )
    await NotificationRepository(ctx.session, ctx.cipher).update(cancelled)
    return [notification_ref(cancelled)]
