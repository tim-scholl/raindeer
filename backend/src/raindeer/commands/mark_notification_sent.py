"""mark_notification_sent: the reminder job records a reminder as sent (system only, ADR-0019).

In the app, marking it sent is the sending: `/v1/now` lists it. An email is marked once the mail
server has taken it. Only a scheduled notification can be sent: one the user's command cancelled
in the meantime stays cancelled.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._reminders import load_notification, notification_ref
from raindeer.db.repositories import NotificationRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import NOTIFICATION_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import NotificationStatus


class MarkNotificationSent(CommandInput):
    notification_id: UUID


@command("mark_notification_sent", input=MarkNotificationSent, actors={ActorKind.SYSTEM})
async def mark_notification_sent(
    ctx: CommandContext, input: MarkNotificationSent
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    notification = await load_notification(ctx, input.notification_id)
    sent = notification.evolve(
        status=NOTIFICATION_LIFECYCLE.transition(notification.status, NotificationStatus.SENT),
        sent_at=ctx.now,
        updated_at=touched_at(ctx, notification),
    )
    await NotificationRepository(ctx.session, ctx.cipher).update(sent)
    return [notification_ref(sent)]
