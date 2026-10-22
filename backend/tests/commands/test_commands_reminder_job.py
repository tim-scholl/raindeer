"""The reminder jobs (`raindeer.worker.reminders`, ADR-0019): the scan queues one job per due
notification, the job sends it in the app or by email and records it.

The jobs are called directly with an injected clock, the in-memory email sender and directory;
the last tests run them through a Procrastinate worker. The Procrastinate wiring is in
tests/test_worker.py.
"""

import dataclasses
import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
import structlog
from command_support import (
    NOW,
    FixedClock,
    read_events,
    read_notifications,
    register,
    seed_deadline,
    seed_notification,
    seed_obligation,
)
from procrastinate.testing import InMemoryConnector

import raindeer.api
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    InMemoryJobQueue,
    dispatch,
)
from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineKind, Locale, NotificationChannel, ObligationKind
from raindeer.domain.models import Notification
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, NotificationStatus, ObligationStatus
from raindeer.notifications.address import EmailAddress
from raindeer.notifications.directory import DirectoryError, InMemoryEmailDirectory
from raindeer.notifications.email import EmailSendError, InMemoryEmailSender, OutgoingEmail
from raindeer.notifications.templates import render_reminder
from raindeer.worker.app import create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.reminders import (
    SEND_TASK,
    ReminderRetryError,
    ReminderServices,
    notification_lock,
    scan_reminders,
    send_reminder,
)
from raindeer.worker.tasks import REMINDER_SERVICES, SCAN_TASK, SERVICES

SUB = "TEST-sub-reminders"
ADDRESS = "TEST-reminder-c4m8@example.test"
APP_URL = "http://localhost:3100"
IN_APP, EMAIL = NotificationChannel.IN_APP, NotificationChannel.EMAIL

# NOW is 29.9.2026 13:00 Helsinki; a deadline due 30 days ahead, as in test_commands_reminders.
IN_30_DAYS = date(2026, 10, 29)
REMINDERS_30 = [
    (14, datetime(2026, 10, 15, 6, 0, tzinfo=UTC)),
    (7, datetime(2026, 10, 22, 6, 0, tzinfo=UTC)),
    (3, datetime(2026, 10, 26, 7, 0, tzinfo=UTC)),
    (1, datetime(2026, 10, 28, 7, 0, tzinfo=UTC)),
]


class _Stalled:
    """`SendJobs` that records the tasks asked about; `running` are the locks of jobs running."""

    def __init__(self, running: frozenset[str] = frozenset()) -> None:
        self.running = running
        self.tasks: list[str] = []

    async def retry_stalled(self, task: str) -> int:
        self.tasks.append(f"retry_stalled:{task}")
        return 0

    async def running_locks(self, task: str) -> frozenset[str]:
        self.tasks.append(f"running_locks:{task}")
        return self.running


@dataclasses.dataclass
class _Setup:
    services: CommandServices
    reminders: ReminderServices
    sender: InMemoryEmailSender
    directory: InMemoryEmailDirectory
    clock: FixedClock

    @property
    def queue(self) -> InMemoryJobQueue:
        assert isinstance(self.services.jobs, InMemoryJobQueue)
        return self.services.jobs

    async def run(self, at: datetime | None = None) -> None:
        """One scan at `at`, then every job it queued, as the worker would."""
        if at is not None:
            self.clock.value = at
        self.queue.jobs.clear()
        await scan_reminders(self.services, _Stalled())
        for job in self.queue.jobs:
            assert job.task == SEND_TASK
            await send_reminder(
                self.services,
                self.reminders,
                UUID(job.args["notification_id"]),
                UUID(job.args["user_id"]),
            )


@pytest.fixture
def setup(services: CommandServices) -> _Setup:
    assert isinstance(services.clock, FixedClock)
    sender = InMemoryEmailSender()
    directory = InMemoryEmailDirectory(users={SUB: (ADDRESS, True)})
    reminders = ReminderServices(sender=sender, directory=directory, app_url=APP_URL)
    return _Setup(services, reminders, sender, directory, services.clock)


async def _user(services: CommandServices, sub: str = SUB) -> UUID:
    return await register(services, sub)


async def _as_user(services: CommandServices, user_id: UUID, name: str, input: Any) -> None:
    await dispatch(
        services, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=new_id()
    )


async def _track(services: CommandServices, user_id: UUID, due: date = IN_30_DAYS) -> UUID:
    deadline = await seed_deadline(services, user_id, due_date=due)
    await _as_user(services, user_id, "track_deadline", {"deadline_id": str(deadline.id)})
    return deadline.id


def _at(notifications: list[Notification], send_at: datetime) -> dict[NotificationChannel, Any]:
    return {n.channel: (n.status, n.sent_at) for n in notifications if n.send_at == send_at}


def _email(kind: DeadlineKind | ObligationKind, due: date, days: int) -> OutgoingEmail:
    rendered = render_reminder(Locale.FI, kind, due, days, APP_URL)
    return OutgoingEmail(to=EmailAddress(ADDRESS), subject=rendered.subject, body=rendered.body)


def _sent(sender: InMemoryEmailSender) -> list[tuple[str, str, str]]:
    return [(e.to.value, e.subject, e.body) for e in sender.sent]


def _expected(emails: list[OutgoingEmail]) -> list[tuple[str, str, str]]:
    return [(ADDRESS, e.subject, e.body) for e in emails]


# --- Sending at each lead time ------------------------------------------------------------


async def test_each_lead_time_sends_one_in_app_and_one_email_reminder(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)

    await setup.run(REMINDERS_30[0][1] - timedelta(minutes=1))
    assert setup.queue.jobs == []
    expected: list[OutgoingEmail] = []
    for lead_days, send_at in REMINDERS_30:
        await setup.run(send_at)
        expected.append(_email(DeadlineKind.RECONSIDERATION_REQUEST, IN_30_DAYS, lead_days))
        notifications = await read_notifications(setup.services, user_id)
        sent = (NotificationStatus.SENT, send_at)
        assert _at(notifications, send_at) == {IN_APP: sent, EMAIL: sent}
        assert _sent(setup.sender) == _expected(expected)

        # A rerun, also a minute later, finds nothing to send.
        events = await read_events(setup.services, user_id)
        await setup.run(send_at + timedelta(minutes=1))
        assert setup.queue.jobs == []
        assert len(setup.sender.sent) == len(expected)
        assert await read_events(setup.services, user_id) == events

    notifications = await read_notifications(setup.services, user_id)
    assert {n.status for n in notifications} == {NotificationStatus.SENT}
    assert len(notifications) == 8


async def test_a_job_queued_twice_sends_once(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    setup.clock.value = REMINDERS_30[0][1]
    await scan_reminders(setup.services, _Stalled())
    jobs = list(setup.queue.jobs)

    for job in jobs + jobs:
        args = (UUID(job.args["notification_id"]), UUID(job.args["user_id"]))
        await send_reminder(setup.services, setup.reminders, *args)

    assert len(setup.sender.sent) == 1


async def test_an_obligation_is_reminded_too(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    input = {
        "kind": "income_reporting",
        "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
        "first_due": "2026-10-15",
    }
    await _as_user(setup.services, user_id, "add_obligation", input)
    # 14 days before 15.10.2026 at 09:00 Helsinki (summer time).
    send_at = datetime(2026, 10, 1, 6, 0, tzinfo=UTC)

    await setup.run(send_at)

    notifications = await read_notifications(setup.services, user_id)
    sent = (NotificationStatus.SENT, send_at)
    assert _at(notifications, send_at) == {IN_APP: sent, EMAIL: sent}
    expected = _email(ObligationKind.INCOME_REPORTING, date(2026, 10, 15), 14)
    assert _sent(setup.sender) == _expected([expected])


async def test_the_email_is_in_the_users_language(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    await _as_user(setup.services, user_id, "update_preferences", {"locale": "sv"})
    await _track(setup.services, user_id)

    await setup.run(REMINDERS_30[0][1])

    rendered = render_reminder(
        Locale.SV, DeadlineKind.RECONSIDERATION_REQUEST, IN_30_DAYS, 14, APP_URL
    )
    assert _sent(setup.sender) == [(ADDRESS, rendered.subject, rendered.body)]


async def test_a_late_email_counts_the_days_from_today(setup: _Setup) -> None:
    # The 3-day reminder of a deadline due 4.10., sent a day late.
    user_id = await _user(setup.services)
    deadline = await seed_deadline(
        setup.services, user_id, DeadlineStatus.TRACKED, due_date=date(2026, 10, 4)
    )
    await seed_notification(
        setup.services,
        user_id,
        ObjectRef(type=ObjectType.DEADLINE, id=deadline.id),
        channel=EMAIL,
        lead_days=3,
        send_at=datetime(2026, 10, 1, 6, 0, tzinfo=UTC),
    )

    await setup.run(datetime(2026, 10, 2, 7, 0, tzinfo=UTC))

    expected = _email(DeadlineKind.RECONSIDERATION_REQUEST, date(2026, 10, 4), 2)
    assert _sent(setup.sender) == _expected([expected])


async def test_on_the_due_date_the_email_is_too_late_and_the_app_still_reminds(
    setup: _Setup,
) -> None:
    user_id = await _user(setup.services)
    deadline = await seed_deadline(
        setup.services, user_id, DeadlineStatus.TRACKED, due_date=date(2026, 10, 1)
    )
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    send_at = datetime(2026, 9, 30, 6, 0, tzinfo=UTC)
    for channel in (IN_APP, EMAIL):
        await seed_notification(setup.services, user_id, about, channel=channel, send_at=send_at)
    # 1.10. 00:30 in Helsinki: the due date has come.
    now = datetime(2026, 9, 30, 21, 30, tzinfo=UTC)

    await setup.run(now)

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at) == {
        IN_APP: (NotificationStatus.SENT, now),
        EMAIL: (NotificationStatus.CANCELLED, None),
    }
    assert setup.sender.sent == []


# --- In-app only --------------------------------------------------------------------------


async def test_email_reminders_off_leaves_the_app_reminder(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    await _as_user(setup.services, user_id, "update_preferences", {"email_reminders": False})
    await _track(setup.services, user_id)
    send_at = REMINDERS_30[0][1]

    await setup.run(send_at)

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at) == {
        IN_APP: (NotificationStatus.SENT, send_at),
        EMAIL: (NotificationStatus.CANCELLED, None),
    }
    assert setup.sender.sent == []


@pytest.mark.parametrize("entry", [None, (ADDRESS, False)], ids=["unknown", "unverified"])
async def test_without_a_verified_address_only_the_app_reminds(
    setup: _Setup, entry: tuple[str, bool] | None
) -> None:
    setup.directory.users.clear()
    if entry is not None:
        setup.directory.users[SUB] = entry
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    send_at = REMINDERS_30[0][1]

    await setup.run(send_at)

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at) == {
        IN_APP: (NotificationStatus.SENT, send_at),
        EMAIL: (NotificationStatus.CANCELLED, None),
    }
    assert setup.sender.sent == []


async def test_a_rejected_email_is_cancelled(setup: _Setup) -> None:
    setup.sender.fail_with = EmailSendError("smtp_rejected")
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    send_at = REMINDERS_30[0][1]

    await setup.run(send_at)

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at)[EMAIL] == (NotificationStatus.CANCELLED, None)


# --- Failures left for the next scan ------------------------------------------------------


def _fail(setup: _Setup, failure: str) -> None:
    if failure.startswith("smtp"):
        setup.sender.fail_with = EmailSendError("smtp_unavailable")
    else:
        setup.directory.fail_with = DirectoryError(failure)  # type: ignore[arg-type]


def _recover(setup: _Setup) -> None:
    setup.sender.fail_with = None
    setup.directory.fail_with = None


@pytest.mark.parametrize(
    "failure", ["smtp_unavailable", "directory_unavailable", "directory_auth_failed"]
)
async def test_a_send_failure_leaves_the_email_for_the_next_scan(
    setup: _Setup, failure: str
) -> None:
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    send_at = REMINDERS_30[0][1]
    _fail(setup, failure)

    with pytest.raises(ReminderRetryError) as raised:
        await setup.run(send_at)
    # The job's error names the reason only.
    assert str(raised.value) == failure
    assert raised.value.__cause__ is None and raised.value.__suppress_context__

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at)[EMAIL] == (NotificationStatus.SCHEDULED, None)
    assert setup.sender.sent == []

    _recover(setup)
    later = send_at + timedelta(minutes=20)
    await setup.run(later)
    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at) == {
        IN_APP: (NotificationStatus.SENT, send_at),
        EMAIL: (NotificationStatus.SENT, later),
    }
    assert len(setup.sender.sent) == 1


# --- Objects no longer open ---------------------------------------------------------------


async def _closed_object(setup: _Setup, user_id: UUID, case: str) -> ObjectRef:
    services = setup.services
    if case.startswith("deadline_"):
        status = DeadlineStatus(case.removeprefix("deadline_"))
        deadline = await seed_deadline(services, user_id, status, due_date=date(2026, 10, 23))
        return ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    if case == "other_due_date":
        deadline = await seed_deadline(
            services, user_id, DeadlineStatus.TRACKED, due_date=date(2026, 10, 30)
        )
        return ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    if case == "obligation_ended":
        obligation = await seed_obligation(
            services, user_id, ObligationStatus.ENDED, next_due=date(2026, 10, 23)
        )
        return ObjectRef(type=ObjectType.OBLIGATION, id=obligation.id)
    if case == "obligation_advanced":
        # Monthly on the 23rd, now due on 23.11.
        obligation = await seed_obligation(
            services,
            user_id,
            recurrence="FREQ=MONTHLY;BYMONTHDAY=23",
            dtstart=date(2026, 10, 23),
            next_due=date(2026, 11, 23),
        )
        return ObjectRef(type=ObjectType.OBLIGATION, id=obligation.id)
    assert case == "missing"
    return ObjectRef(type=ObjectType.DEADLINE, id=new_id())


@pytest.mark.parametrize(
    "case",
    [
        "deadline_proposed",
        "deadline_dismissed",
        "deadline_done",
        "deadline_missed",
        "other_due_date",
        "obligation_ended",
        "obligation_advanced",
        "missing",
    ],
)
@pytest.mark.parametrize("channel", [IN_APP, EMAIL])
async def test_a_reminder_for_an_object_no_longer_open_is_cancelled(
    setup: _Setup, case: str, channel: NotificationChannel
) -> None:
    user_id = await _user(setup.services)
    about = await _closed_object(setup, user_id, case)
    # The 1-day reminder for 23.10.2026.
    notification = await seed_notification(setup.services, user_id, about, channel=channel)

    await setup.run(notification.send_at)

    (stored,) = await read_notifications(setup.services, user_id)
    assert (stored.status, stored.sent_at) == (NotificationStatus.CANCELLED, None)
    assert setup.sender.sent == []


async def test_a_reminder_already_resolved_is_left_alone(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    deadline_id = await _track(setup.services, user_id)
    setup.clock.value = REMINDERS_30[0][1]
    await scan_reminders(setup.services, _Stalled())
    # The user completes the deadline before the jobs run.
    await _as_user(setup.services, user_id, "complete_deadline", {"deadline_id": str(deadline_id)})
    notifications = await read_notifications(setup.services, user_id)
    events = await read_events(setup.services, user_id)

    for job in setup.queue.jobs:
        await send_reminder(
            setup.services,
            setup.reminders,
            UUID(job.args["notification_id"]),
            UUID(job.args["user_id"]),
        )

    assert await read_notifications(setup.services, user_id) == notifications
    assert await read_events(setup.services, user_id) == events
    assert setup.sender.sent == []


async def test_a_deleted_users_reminder_is_skipped(setup: _Setup) -> None:
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    setup.clock.value = REMINDERS_30[0][1]
    await scan_reminders(setup.services, _Stalled())
    await _as_user(setup.services, user_id, "delete_account", {"confirm": True})

    for job in setup.queue.jobs:
        await send_reminder(
            setup.services,
            setup.reminders,
            UUID(job.args["notification_id"]),
            UUID(job.args["user_id"]),
        )

    assert setup.sender.sent == []


# --- The scan -----------------------------------------------------------------------------


async def test_the_scan_queues_the_due_notifications_of_every_user(setup: _Setup) -> None:
    now = datetime(2026, 10, 22, 6, 0, tzinfo=UTC)
    first, second = await _user(setup.services), await _user(setup.services, "TEST-sub-second")
    due_earlier = await seed_notification(
        setup.services, first, send_at=now - timedelta(days=1), channel=EMAIL
    )
    due_now = await seed_notification(setup.services, second, send_at=now)
    for status in (NotificationStatus.SENT, NotificationStatus.CANCELLED):
        await seed_notification(
            setup.services, first, status=status, send_at=now - timedelta(hours=1)
        )
    await seed_notification(setup.services, first, send_at=now + timedelta(seconds=1))
    stalled = _Stalled()
    setup.clock.value = now

    assert await scan_reminders(setup.services, stalled) == 2

    # Dead workers' jobs go back first, so they don't count as running.
    assert stalled.tasks == [f"retry_stalled:{SEND_TASK}", f"running_locks:{SEND_TASK}"]
    # In-app before email, then by time.
    assert [(j.task, dict(j.args), j.lock) for j in setup.queue.jobs] == [
        (
            SEND_TASK,
            {"notification_id": str(n.id), "user_id": str(n.user_id)},
            notification_lock(n.id),
        )
        for n in (due_now, due_earlier)
    ]


async def test_the_scan_skips_a_notification_whose_job_is_running(setup: _Setup) -> None:
    # A second job would collide with the running one's retry on the queueing lock, which
    # Procrastinate leaves running for good (task 4.9 review).
    user_id = await _user(setup.services)
    running = await seed_notification(setup.services, user_id, send_at=NOW)
    waiting = await seed_notification(setup.services, user_id, send_at=NOW, channel=EMAIL)
    setup.clock.value = NOW

    queued = await scan_reminders(
        setup.services, _Stalled(frozenset({notification_lock(running.id)}))
    )

    assert queued == 1
    assert [job.args["notification_id"] for job in setup.queue.jobs] == [str(waiting.id)]


async def test_a_keycloak_id_the_directory_refuses_cancels_the_email(setup: _Setup) -> None:
    class _Refuses(InMemoryEmailDirectory):
        async def verified_address(self, keycloak_sub: str) -> EmailAddress | None:
            raise ValueError("TEST: not a UUID")

    setup = dataclasses.replace(
        setup, reminders=dataclasses.replace(setup.reminders, directory=_Refuses())
    )
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    send_at = REMINDERS_30[0][1]

    await setup.run(send_at)

    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, send_at) == {
        IN_APP: (NotificationStatus.SENT, send_at),
        EMAIL: (NotificationStatus.CANCELLED, None),
    }


def test_the_lock_names_the_notification() -> None:
    notification_id = new_id()
    assert notification_lock(notification_id) == f"notification:{notification_id}"


# --- Through the worker: no address anywhere ----------------------------------------------


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture) -> Iterator[list[Any]]:
    with structlog.testing.capture_logs() as captured, caplog.at_level(logging.DEBUG):
        yield captured


async def test_no_job_argument_log_line_or_event_holds_the_address(
    setup: _Setup,
    logs: list[Any],
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    user_id = await _user(setup.services)
    await _track(setup.services, user_id)
    app = create_worker_app(Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/x"))
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        services = dataclasses.replace(setup.services, jobs=ProcrastinateJobQueue(app))
        context = {SERVICES: services, REMINDER_SERVICES: setup.reminders}
        async with app.open_async():
            # The 14-day reminder goes out; the 7-day email fails on SMTP and waits for a retry.
            for (_, send_at), failure in zip(REMINDERS_30[:2], [None, "smtp"], strict=True):
                setup.clock.value = send_at
                if failure:
                    _fail(setup, failure)
                await app.tasks[SCAN_TASK].defer_async(timestamp=int(send_at.timestamp()))
                await app.run_worker_async(
                    wait=False, install_signal_handlers=False, additional_context=context
                )

    jobs = [job for job in connector.jobs.values() if job["task_name"] == SEND_TASK]
    assert sorted(job["status"] for job in jobs) == ["succeeded"] * 3 + ["todo"]
    notifications = await read_notifications(setup.services, user_id)
    assert _at(notifications, REMINDERS_30[1][1])[EMAIL] == (NotificationStatus.SCHEDULED, None)
    # The address was in play: the first email went to it.
    assert _sent(setup.sender)[0][0] == ADDRESS

    events = [event.model_dump_json() for event in await read_events(setup.services, user_id)]
    captured = capsys.readouterr()
    for where in [repr(list(connector.jobs.values())), repr(logs), caplog.text, *events]:
        assert ADDRESS not in where
    assert ADDRESS not in captured.out + captured.err
    # The failed send was logged, by reason.
    assert any(log.get("reason") == "smtp_unavailable" for log in logs)


def test_the_api_never_builds_the_email_directory_or_sender() -> None:
    # Only the worker uses the notifier client's secret (ADR-0019). The API imports the worker's
    # task module for its queue app, so this checks what the API's own code names.
    api_dir = Path(raindeer.api.__file__).parent
    for path in sorted(api_dir.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        for name in ("notifications", "notifier", "EmailDirectory", "EmailSender"):
            assert name not in source, f"{path.name} names {name}"
