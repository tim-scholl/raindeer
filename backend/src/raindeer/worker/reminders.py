"""The reminder jobs (ADR-0019). Procrastinate wiring is in `raindeer.worker.tasks`.

`scan_reminders` runs every minute: it puts a dead worker's send jobs back in the queue, then
queues one `send_reminder` job per notification still `scheduled` whose time has come, across
users, in-app ones first. Each job has the notification's queueing lock, so a waiting job (a
retry too) is never doubled; a notification whose job is running is skipped, since a second job
would collide with the first's retry on that lock. A job that runs after another finished finds
the notification sent.

`send_reminder` sends one notification as the system actor `reminders`:
- its object must still be open (a tracked deadline, an active obligation) and due on the date
  the reminder is for; otherwise it is cancelled (`object_closed`);
- in the app, marking it sent is the sending (`/v1/now` lists it);
- by email: off in the user's preferences, no verified address in Keycloak (or a Keycloak id
  it refuses), or the due date
  already come (`too_late`) cancels it; otherwise it is rendered in the user's language, sent,
  then marked sent. Delivery is at least once: a crash between sending and marking sends again.
  A mail server that refuses it for good cancels it (`email_rejected`).
- Keycloak or the mail server unavailable (or the notifier client refused) raises
  `ReminderRetryError` for the queue to retry; after the retries the notification stays
  `scheduled` for the next scan.

The email address lives only in this job's memory: never in a job argument, a log line, an
event or an error. Logs carry ids, the channel and reason codes.
"""

from dataclasses import dataclass
from datetime import date
from typing import Final, Protocol
from uuid import UUID

import structlog

from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands.cancel_notification import CancelReason
from raindeer.db.repositories import (
    DeadlineRepository,
    NotificationRepository,
    ObligationRepository,
    UserRepository,
)
from raindeer.db.repositories.reminders import due_notifications
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale, NotificationChannel
from raindeer.domain.models import Notification
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, NotificationStatus, ObligationStatus
from raindeer.engines.deadlines.reminders import reminded_due_date
from raindeer.notifications.directory import DirectoryError, EmailDirectory
from raindeer.notifications.email import EmailSender, EmailSendError, OutgoingEmail
from raindeer.notifications.templates import ReminderKind, render_reminder
from raindeer.queries._view import ViewContext, ViewNotFoundError, open_view

logger = structlog.get_logger(__name__)

SEND_TASK: Final = "raindeer.worker.send_reminder"
REMINDER_JOB: Final = "reminders"


def notification_lock(notification_id: UUID) -> str:
    return f"notification:{notification_id}"


class ReminderRetryError(Exception):
    """Raised for the queue to retry the job; carries the reason code only."""


@dataclass(frozen=True, slots=True)
class ReminderServices:
    """What the send job needs besides the command services; built by the worker only."""

    sender: EmailSender
    directory: EmailDirectory
    # The link in the email.
    app_url: str


class SendJobs(Protocol):
    async def retry_stalled(self, task: str) -> int:
        """Put `task`'s jobs whose worker died back in the queue; returns how many."""
        ...

    async def running_locks(self, task: str) -> frozenset[str]:
        """The queueing locks of `task`'s jobs running now."""
        ...


# --- The scan -------------------------------------------------------------------------------


async def scan_reminders(services: CommandServices, send_jobs: SendJobs) -> int:
    """Queue a send job for each due notification without a running one; returns how many
    were queued (a job still waiting makes that a no-op).

    A dead worker's jobs go back first: Procrastinate leaves them running for good, which would
    keep their notifications out of the scan.
    """
    stalled = await send_jobs.retry_stalled(SEND_TASK)
    running = await send_jobs.running_locks(SEND_TASK)
    async with services.session_factory() as session:
        due = await due_notifications(session, now=services.clock.now())
    queued = 0
    for notification in due:
        lock = notification_lock(notification.notification_id)
        if lock in running:
            continue
        args = {
            "notification_id": str(notification.notification_id),
            "user_id": str(notification.user_id),
        }
        await services.jobs.defer(SEND_TASK, args, lock=lock)
        queued += 1
    logger.info("reminder_scan", stalled=stalled, due=len(due), queued=queued)
    return queued


# --- Sending one ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Reminder:
    """What one send needs, read in one transaction."""

    notification: Notification
    # None when the object is no longer open or no longer due on the reminded date.
    kind: ReminderKind | None
    due: date
    today: date
    locale: Locale
    email_reminders: bool
    keycloak_sub: str


@dataclass(frozen=True, slots=True)
class _Run:
    services: CommandServices
    notification_id: UUID
    user_id: UUID
    correlation_id: UUID

    async def command(self, name: str, channel: NotificationChannel, **input: str) -> bool:
        """Run the command on the notification; False if a command of the user resolved it
        first, or the user is gone."""
        try:
            await dispatch(
                self.services,
                name,
                {"notification_id": str(self.notification_id), **input},
                actor=Actor.system(REMINDER_JOB),
                user_id=self.user_id,
                # Each run is its own change; a rerun must not replay an earlier one.
                idempotency_key=new_id(),
                correlation_id=self.correlation_id,
            )
        except (TransitionNotAllowedError, ObjectNotFoundError):
            # After an email went out, this tells a stray copy apart.
            self.log("reminder_already_resolved", command=name, channel=channel.value)
            return False
        return True

    async def cancel(self, reason: CancelReason, channel: NotificationChannel) -> None:
        if await self.command("cancel_notification", channel, reason=reason.value):
            self.log("reminder_cancelled", channel=channel.value, reason=reason.value)

    def log(self, event: str, **fields: str) -> None:
        logger.info(
            event,
            notification_id=str(self.notification_id),
            user_id=str(self.user_id),
            **fields,
        )


async def send_reminder(
    services: CommandServices,
    reminders: ReminderServices,
    notification_id: UUID,
    user_id: UUID,
) -> None:
    """One run of the send job; see the module docstring."""
    run = _Run(services, notification_id, user_id, new_id())
    try:
        async with open_view(services, user_id) as view:
            reminder = await _read(view, notification_id, user_id)
    except ViewNotFoundError:
        # The user deleted the account, and the notification with it.
        run.log("reminder_user_gone")
        return
    if reminder is None or reminder.notification.status is not NotificationStatus.SCHEDULED:
        run.log("reminder_not_needed")
        return
    channel = reminder.notification.channel
    if reminder.kind is None:
        await run.cancel(CancelReason.OBJECT_CLOSED, channel)
        return
    if channel is NotificationChannel.EMAIL:
        reason = await _email(run, reminders, reminder, reminder.kind)
        if reason is not None:
            await run.cancel(reason, channel)
            return
    if await run.command("mark_notification_sent", channel):
        run.log("reminder_sent", channel=channel.value)


async def _read(view: ViewContext, notification_id: UUID, user_id: UUID) -> _Reminder | None:
    notification = await view.repo(NotificationRepository).get(notification_id)
    user = await UserRepository(view.session).get(user_id)
    if notification is None or user is None:
        return None
    # A live user has these (the tombstone has no key, so `open_view` refused it).
    assert user.locale is not None and user.email_reminders is not None
    assert user.keycloak_sub is not None
    due = reminded_due_date(notification.lead_days, notification.send_at)
    kind = await _open_kind(view, notification.object_ref, due)
    return _Reminder(
        notification=notification,
        kind=kind,
        due=due,
        today=view.today,
        locale=user.locale,
        email_reminders=user.email_reminders,
        keycloak_sub=user.keycloak_sub,
    )


async def _open_kind(view: ViewContext, about: ObjectRef, due: date) -> ReminderKind | None:
    """The kind of the object the reminder is about, if it is still open and due on `due`."""
    if about.type is ObjectType.DEADLINE:
        deadline = await view.repo(DeadlineRepository).get(about.id)
        if (
            deadline is not None
            and deadline.status is DeadlineStatus.TRACKED
            and deadline.due_date == due
        ):
            return deadline.kind
    elif about.type is ObjectType.OBLIGATION:
        obligation = await view.repo(ObligationRepository).get(about.id)
        if (
            obligation is not None
            and obligation.status is ObligationStatus.ACTIVE
            and obligation.next_due == due
        ):
            return obligation.kind
    return None


async def _email(
    run: _Run, reminders: ReminderServices, reminder: _Reminder, kind: ReminderKind
) -> CancelReason | None:
    """Send the email; the reason to cancel it instead, or None once the server has it."""
    if not reminder.email_reminders:
        return CancelReason.EMAIL_OFF
    days_left = (reminder.due - reminder.today).days
    if days_left < 1:
        return CancelReason.TOO_LATE
    failure: str | None = None
    try:
        address = await reminders.directory.verified_address(reminder.keycloak_sub)
    except DirectoryError as error:
        failure = error.reason
    except ValueError:
        # A Keycloak id that isn't a UUID: Keycloak can't have an address for it.
        return CancelReason.NO_VERIFIED_ADDRESS
    else:
        if address is None:
            return CancelReason.NO_VERIFIED_ADDRESS
        rendered = render_reminder(
            reminder.locale, kind, reminder.due, days_left, reminders.app_url
        )
        email = OutgoingEmail(to=address, subject=rendered.subject, body=rendered.body)
        try:
            await reminders.sender.send(email)
        except EmailSendError as error:
            if error.reason == "smtp_rejected":
                return CancelReason.EMAIL_REJECTED
            failure = error.reason
    if failure is not None:
        # Outside the handler: the retry error carries neither cause nor context.
        run.log("reminder_retry", channel=NotificationChannel.EMAIL.value, reason=failure)
        raise ReminderRetryError(failure) from None
    return None
