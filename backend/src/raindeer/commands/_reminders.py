"""Scheduling and cancelling an object's reminders (ADR-0019).

The commands that change a tracked deadline or an active obligation call these in their own
transaction. The send times come from the reminder engine; each lead time still ahead gets one
notification per channel. Whether the email can go out (an address, the user's preference) is
decided when it is sent, not here.
"""

from datetime import date
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import NotFoundError, NotificationRepository
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import NotificationChannel
from raindeer.domain.lifecycles import NOTIFICATION_LIFECYCLE
from raindeer.domain.models import Notification
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import NotificationStatus
from raindeer.engines.deadlines.reminders import reminder_times

CHANNELS = (NotificationChannel.IN_APP, NotificationChannel.EMAIL)


def notification_ref(notification: Notification) -> ResultRef:
    return ResultRef(
        type=ObjectType.NOTIFICATION, id=notification.id, status=notification.status.value
    )


async def load_notification(ctx: CommandContext, notification_id: UUID) -> Notification:
    repository = NotificationRepository(ctx.session, ctx.cipher)
    notification = await repository.get_for_update(notification_id)
    if notification is None:
        raise NotFoundError(f"no notification {notification_id} for this user")
    return notification


async def schedule(ctx: CommandContext, about: ObjectRef, due_date: date) -> list[ResultRef]:
    """Schedule the reminders for `about` due on `due_date` that are not yet past.

    A time the object already has a notification for, on that channel and in any status, is
    skipped, so scheduling again adds nothing and never revives a cancelled reminder.
    """
    repository = NotificationRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for reminder in reminder_times(due_date, ctx.now):
        for channel in CHANNELS:
            notification = Notification(
                id=new_id(),
                user_id=ctx.user_id,
                origin_event_id=ctx.event_id,
                created_at=ctx.now,
                updated_at=ctx.now,
                object_ref=about,
                channel=channel,
                send_at=reminder.send_at,
                lead_days=reminder.lead_days,
                status=NotificationStatus.SCHEDULED,
            )
            if await repository.add_if_absent(notification):
                refs.append(notification_ref(notification))
    return refs


async def cancel(ctx: CommandContext, about: ObjectRef) -> list[ResultRef]:
    """Cancel the reminders for `about` not yet sent; sent ones stay as they are."""
    repository = NotificationRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for notification in await repository.list_scheduled_about_for_update(about):
        status = NOTIFICATION_LIFECYCLE.transition(
            notification.status, NotificationStatus.CANCELLED
        )
        cancelled = notification.evolve(status=status, updated_at=touched_at(ctx, notification))
        await repository.update(cancelled)
        refs.append(notification_ref(cancelled))
    return refs
