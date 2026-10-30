"""Phase 4 end to end over HTTP: deadlines from reviewed letters, reminders, missed deadlines.

Each golden Kela decision, uploaded and reviewed on the recorded phase 3 model answers, gets one
proposed deadline and one `deadline_found` card with the date the rules table gives. The dates
are checked twice: against the ones written here and against task 4.3's golden cases
(`tests/engines/deadlines/cases/golden.yaml`), which the engine's case test computes.

Then Aleksi's story, the clock set at each step. In May he tracks his yleistuki letter's
deadline, gets its reminders at 14, 7, 3 and 1 days and lets it pass: the daily job marks it
missed, it leaves the inbox, and he can still complete it. In September he tracks the revised
housing allowance letter's deadline and adds a monthly income report; the reminder jobs run at
each lead time, 09:00 in Helsinki across the end of summer time, in the app and by email over
SMTP to Mailpit. Completing the deadline cancels its last two reminders; the daily job moves the
report on to December. The jobs are the functions the worker's Procrastinate tasks call (the
wiring is in tests/test_worker.py); only intake gets model answers.
"""

import re
import warnings
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import httpx
import pytest
import yaml
from integration_support import Steps

from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._intake import INTAKE_JOB
from raindeer.db.repositories import NotificationRepository, UserKeyRepository
from raindeer.dev.support import (
    Api,
    intake_models,
    job_queue,
    pdf_rendering,
    review_input,
    run_jobs,
    settable_clock,
    upload_golden,
    user_id_of,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineKind, Locale, NotificationChannel, ObligationKind
from raindeer.domain.models import Notification
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.notifications.directory import InMemoryEmailDirectory
from raindeer.notifications.email import SmtpEmailSender
from raindeer.notifications.templates import ReminderKind, render_reminder
from raindeer.security.crypto import FieldCipher
from raindeer.worker.daily import DAILY_JOB, DAILY_TASK, run_daily, scan_past_due
from raindeer.worker.reminders import (
    REMINDER_JOB,
    SEND_TASK,
    ReminderServices,
    scan_reminders,
    send_reminder,
)

USER, SYSTEM = ActorKind.USER, ActorKind.SYSTEM
# One reminder sent in the app and by email, in-app first.
SENT: Final = [("mark_notification_sent", SYSTEM, REMINDER_JOB)] * 2
# The daily job runs both commands, each recorded even when the other was the reason.
DAILY: Final = [
    ("mark_deadlines_missed", SYSTEM, DAILY_JOB),
    ("advance_obligations", SYSTEM, DAILY_JOB),
]
IN_APP, EMAIL = NotificationChannel.IN_APP, NotificationChannel.EMAIL
GOLDEN = load_golden(GOLDEN_DIR)
GOLDEN_CASES: Final = Path(__file__).parents[1] / "engines" / "deadlines" / "cases" / "golden.yaml"
APP_URL: Final = "http://localhost:3100"

RECONSIDERATION: Final = DeadlineKind.RECONSIDERATION_REQUEST.value
# Each golden Kela decision's deadline as the rules table gives it (task 4.3 notes): the date,
# the kind and the assumptions of an estimate. The housing allowance and yleistuki letters name
# a reconsideration where the acts give a valitus, so their letter's 30 days are an estimate.
KELA_DEADLINES: Final = {
    # Electronic, sent 16.9.2026 -> served 23.9. (Kela's 7th day) -> 23.10.2026.
    "aleksi-housing-allowance-revised": ("2026-10-23", ["letter_period_only"]),
    # Post, sent 4.9. -> served 11.9. -> Sunday 11.10. -> 12.10.2026.
    "sanna-housing-allowance": ("2026-10-12", ["letter_period_only"]),
    # Post, sent 12.6. -> served 19.6. (Midsummer Eve) -> Sunday 19.7. -> 20.7.2026.
    "mikael-bostadsbidrag": ("2026-07-20", ["letter_period_only"]),
    # No sending date: decided 8.5. -> served 15.5. -> Sunday 14.6. -> 15.6.2026.
    "aleksi-yleistuki": ("2026-06-15", ["sent_date_from_decision_date", "letter_period_only"]),
    # No delivery method: sent 29.9., in person the earliest -> 29.10.2026 (434/2003 § 49 c).
    "jari-toimeentulotuki": ("2026-10-29", ["shortest_delivery"]),
}
YLEISTUKI, REVISED = "aleksi-yleistuki", "aleksi-housing-allowance-revised"

# Reminders go out at 09:00 Helsinki: 06:00 UTC in summer time, 07:00 from 25.10.2026.
YLEISTUKI_REMINDERS: Final = [
    (14, datetime(2026, 6, 1, 6, tzinfo=UTC)),
    (7, datetime(2026, 6, 8, 6, tzinfo=UTC)),
    (3, datetime(2026, 6, 12, 6, tzinfo=UTC)),
    (1, datetime(2026, 6, 14, 6, tzinfo=UTC)),
]
REVISED_REMINDERS: Final = [
    (14, datetime(2026, 10, 9, 6, tzinfo=UTC)),
    (7, datetime(2026, 10, 16, 6, tzinfo=UTC)),
    (3, datetime(2026, 10, 20, 6, tzinfo=UTC)),
    (1, datetime(2026, 10, 22, 6, tzinfo=UTC)),
]
REPORT_DUE: Final = date(2026, 11, 5)
REPORT_REMINDERS: Final = [
    (14, datetime(2026, 10, 22, 6, tzinfo=UTC)),
    (7, datetime(2026, 10, 29, 7, tzinfo=UTC)),
    (3, datetime(2026, 11, 2, 7, tzinfo=UTC)),
    (1, datetime(2026, 11, 4, 7, tzinfo=UTC)),
]
# Nothing in the emails says who wrote the letter, about what, to whom, or how much.
NOT_IN_EMAILS: Final = re.compile(
    r"\b(kela|fpa|aleksi|asumistuki|bostadsbidrag|yleistuki|toimeentulotuki|eur|euroa?)\b|€",
    re.IGNORECASE,
)
INTAKE_STEPS: Final = ("start_document_intake", "record_extraction")


def _golden_cases() -> dict[str, dict[str, Any]]:
    cases = yaml.safe_load(GOLDEN_CASES.read_text(encoding="utf-8"))
    return {case["id"].removeprefix("golden-"): case["expected"] for case in cases}


class _NoStalledJobs:
    """The worker's job queue as the scans see it: no dead worker's jobs, none running."""

    async def retry_stalled(self, task: str) -> int:
        return 0

    async def running_locks(self, task: str) -> frozenset[str]:
        return frozenset()


# --- Helpers ----------------------------------------------------------------------------------


async def _upload_and_review(api: Api, steps: Steps, user_id: UUID, document: str) -> UUID:
    """Upload a golden PDF on its receipt date, run intake, review it as read; returns the
    document's id. The clock stays on the receipt date."""
    me = str(user_id)
    rendering = pdf_rendering(f"{document}.pdf", GOLDEN[document])
    document_id = await upload_golden(api, rendering)
    await run_jobs(api, intake_models([rendering]))
    detail = await api.get(f"/v1/documents/{document_id}")
    await api.command("review_document", review_input(detail))
    # Confirming a decision asks for a cross-check.
    assert await run_jobs(api, intake_models([])) == [CROSSCHECK_TASK]
    await steps.expect(
        user_id,
        ("register_document", USER, me),
        (INTAKE_STEPS[0], SYSTEM, INTAKE_JOB),
        (INTAKE_STEPS[1], SYSTEM, INTAKE_JOB),
        ("review_document", USER, me),
        ("record_crosscheck", SYSTEM, CROSSCHECK_JOB),
    )
    return document_id


def _deadline_cards(now: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in now["findings"] if f["kind"] == "deadline_found"]


def _entry(timeline: dict[str, Any], kind: str, object_id: str) -> dict[str, Any]:
    (entry,) = [e for e in timeline["entries"] if e["kind"] == kind and e["id"] == object_id]
    return entry


async def _notifications(api: Api, user_id: UUID, about: ObjectRef) -> list[Notification]:
    """Every reminder of `about`, read from the table: no view lists the whole plan (Now shows
    the latest sent, the timeline the next one)."""
    async with api.services.session_factory() as session:
        wrapped = await UserKeyRepository(session).get(user_id)
        assert wrapped is not None
        key = api.services.key_provider.unwrap(wrapped.wrapped, wrapped.key_version, user_id)
        notifications = await NotificationRepository(session, FieldCipher(key, user_id)).list()
    return [n for n in notifications if n.object_ref == about]


def _plan(notifications: list[Notification]) -> list[tuple[int, NotificationChannel, datetime]]:
    return sorted(((n.lead_days, n.channel, n.send_at) for n in notifications), reverse=True)


def _statuses(notifications: list[Notification]) -> dict[tuple[int, NotificationChannel], str]:
    return {(n.lead_days, n.channel): n.status.value for n in notifications}


async def _send_reminders(api: Api, reminders: ReminderServices, at: datetime) -> int:
    """One reminder scan at `at`, then every send job it queued, as the worker would; returns
    how many it queued."""
    settable_clock(api).value = at
    queue = job_queue(api)
    assert queue.jobs == []
    queued = await scan_reminders(api.services, _NoStalledJobs())
    while queue.jobs:
        job = queue.jobs.pop(0)
        assert job.task == SEND_TASK
        await send_reminder(
            api.services,
            reminders,
            UUID(job.args["notification_id"]),
            UUID(job.args["user_id"]),
        )
    return queued


async def _run_daily(api: Api, at: datetime) -> int:
    """The daily scan at `at`, then the job it queued; returns how many it queued."""
    settable_clock(api).value = at
    queue = job_queue(api)
    queued = await scan_past_due(api.services, _NoStalledJobs())
    while queue.jobs:
        job = queue.jobs.pop(0)
        assert job.task == DAILY_TASK
        await run_daily(api.services, UUID(job.args["user_id"]))
    return queued


class Mailbox:
    """The test user's emails in Mailpit. `new` returns those not seen before: Mailpit's times
    can't order emails sent within the same second."""

    def __init__(self, url: str, address: str) -> None:
        self.url = url
        self.address = address
        self.seen: set[str] = set()

    async def _ids(self, client: httpx.AsyncClient) -> list[str]:
        query = {"query": f'to:"{self.address}"'}
        response = (await client.get("/api/v1/search", params=query)).raise_for_status()
        return [message["ID"] for message in response.json()["messages"]]

    async def new(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(base_url=self.url, timeout=5) as client:
            ids = [i for i in await self._ids(client) if i not in self.seen]
            self.seen.update(ids)
            return [
                (await client.get(f"/api/v1/message/{i}")).raise_for_status().json() for i in ids
            ]

    async def clear(self) -> None:
        """Delete the test's emails; a failure here only warns, so it can't hide the test's."""
        try:
            async with httpx.AsyncClient(base_url=self.url, timeout=5) as client:
                ids = await self._ids(client)
                if ids:
                    response = await client.request("DELETE", "/api/v1/messages", json={"IDs": ids})
                    response.raise_for_status()
        except httpx.HTTPError as error:
            warnings.warn(f"Mailpit: the test's emails weren't deleted ({error})", stacklevel=1)


def _check_email(
    message: dict[str, Any],
    address: str,
    subject: str,
    kind: ReminderKind,
    due: date,
    days_left: int,
) -> None:
    """The email as the Finnish template renders it, to the user's address only."""
    assert [to["Address"] for to in message["To"]] == [address]
    assert message["Subject"] == subject
    expected = render_reminder(Locale.FI, kind, due, days_left, APP_URL)
    # SMTP sends the lines with CRLF.
    assert message["Text"].replace("\r\n", "\n").strip() == expected.body.strip()
    shown = message["Subject"] + "\n" + message["Text"]
    assert NOT_IN_EMAILS.search(shown) is None, shown


# --- Each golden Kela decision (phase 4 criterion 2) ------------------------------------------


def test_the_expected_dates_are_the_golden_cases() -> None:
    """The dates written here are the ones the engine's golden cases compute (task 4.3)."""
    cases = _golden_cases()
    assert set(cases) == set(KELA_DEADLINES)
    for document, (due, assumptions) in KELA_DEADLINES.items():
        case = cases[document]
        assert (case["due_date"].isoformat(), case["assumptions"]) == (due, assumptions)
        assert case["kind"] == RECONSIDERATION


@pytest.mark.parametrize("document", list(KELA_DEADLINES))
async def test_a_reviewed_golden_kela_decision_gets_its_deadline(api: Api, document: str) -> None:
    await api.get("/v1/now")
    user_id = await user_id_of(api)
    steps = Steps(api)
    await steps.expect(user_id, ("register_user", SYSTEM, "first_sign_in"))
    expected = _golden_cases()[document]

    document_id = await _upload_and_review(api, steps, user_id, document)

    detail = await api.get(f"/v1/documents/{document_id}")
    rows = {d["id"] for d in detail["decisions"]}
    assert rows and "proposed" not in {d["status"] for d in detail["decisions"]}
    (card,) = _deadline_cards(await api.get("/v1/now"))
    payload = card["payload"]
    due, assumptions = KELA_DEADLINES[document]
    assert (payload["due_date"], payload["assumptions"]) == (due, assumptions)
    assert (payload["due_date"], payload["assumptions"]) == (
        expected["due_date"].isoformat(),
        expected["assumptions"],
    )
    assert payload["source_decision"]["id"] in rows
    deadline_id = payload["deadline"]["id"]
    assert card["actions_on"] == {"type": "deadline", "id": deadline_id}

    # One deadline for the letter, proposed, as the card says.
    timeline = await api.get("/v1/timeline")
    deadlines = [e for e in timeline["entries"] if e["kind"] == "deadline"]
    assert [e["id"] for e in deadlines] == [deadline_id]
    (entry,) = deadlines
    assert (entry["status"], entry["deadline_kind"]) == ("proposed", expected["kind"])
    assert (entry["due"]["value"], entry["assumptions"]) == (due, assumptions)
    # Nothing is reminded before the user tracks it.
    assert entry["next_reminder_at"] is None


# --- Aleksi's flow ----------------------------------------------------------------------------


@pytest.mark.mailpit
async def test_phase4_flow(api: Api, mailpit: str) -> None:
    steps = Steps(api)
    await api.get("/v1/now")
    user_id = await user_id_of(api)
    me = str(user_id)
    await steps.expect(user_id, ("register_user", SYSTEM, "first_sign_in"))
    address = f"TEST-{new_id().hex}@example.test"
    mailbox = Mailbox(mailpit, address)
    reminders = ReminderServices(
        # Mailpit's SMTP port as `just up` and CI publish it, rather than read from
        # infra/compose/.env (as in test_notifications_email.py); only its web URL can be moved.
        sender=SmtpEmailSender(
            host="localhost", port=1025, sender="rAIndeer <noreply@raindeer.invalid>"
        ),
        directory=InMemoryEmailDirectory({api.sub: (address, True)}),
        app_url=APP_URL,
    )
    try:
        await _flow(api, steps, user_id, me, reminders, mailbox)
    finally:
        await mailbox.clear()


async def _flow(
    api: Api, steps: Steps, user_id: UUID, me: str, reminders: ReminderServices, mailbox: Mailbox
) -> None:
    await api.command("update_preferences", {"locale": "fi", "email_reminders": True})
    await steps.expect(user_id, ("update_preferences", USER, me))

    # --- May: the yleistuki letter's deadline, reminded and missed ---------------------------
    await _upload_and_review(api, steps, user_id, YLEISTUKI)
    (card,) = _deadline_cards(await api.get("/v1/now"))
    yleistuki_id = card["payload"]["deadline"]["id"]
    yleistuki = ObjectRef(type=ObjectType.DEADLINE, id=UUID(yleistuki_id))
    await api.command("track_deadline", {"deadline_id": yleistuki_id})
    await steps.expect(user_id, ("track_deadline", USER, me))
    now = await api.get("/v1/now")
    assert _deadline_cards(now) == [] and now["open_deadline_count"] == 1
    # Four reminders in each channel, at 09:00 Helsinki.
    assert _plan(await _notifications(api, user_id, yleistuki)) == sorted(
        [(lead, channel, at) for lead, at in YLEISTUKI_REMINDERS for channel in (IN_APP, EMAIL)],
        reverse=True,
    )

    # A minute early, nothing is due.
    assert await _send_reminders(api, reminders, datetime(2026, 6, 1, 5, 59, tzinfo=UTC)) == 0
    yleistuki_due = date(2026, 6, 15)
    for lead, at in YLEISTUKI_REMINDERS:
        assert await _send_reminders(api, reminders, at) == 2
        await steps.expect(user_id, *SENT)
        (shown,) = (await api.get("/v1/now"))["reminders"]
        assert (shown["about"], shown["lead_days"]) == (yleistuki.model_dump(mode="json"), lead)
        (message,) = await mailbox.new()
        _check_email(
            message,
            mailbox.address,
            "Muistutus: Oikaisuvaatimuksen määräaika, 15.6.2026",
            DeadlineKind.RECONSIDERATION_REQUEST,
            yleistuki_due,
            lead,
        )
    assert set(_statuses(await _notifications(api, user_id, yleistuki)).values()) == {"sent"}

    # Due today it is still open, until midnight in Helsinki (21:00 UTC); after it the daily job
    # marks it missed.
    assert await _run_daily(api, datetime(2026, 6, 15, 20, 30, tzinfo=UTC)) == 0
    assert await _run_daily(api, datetime(2026, 6, 15, 21, 30, tzinfo=UTC)) == 1
    await steps.expect(user_id, *DAILY)
    now = await api.get("/v1/now")
    assert now["open_deadline_count"] == 0 and now["reminders"] == []
    assert now["findings"] == []
    entry = _entry(await api.get("/v1/timeline"), "deadline", yleistuki_id)
    assert entry["status"] == "missed" and entry["next_reminder_at"] is None
    # He can still complete it.
    await api.command("complete_deadline", {"deadline_id": yleistuki_id})
    await steps.expect(user_id, ("complete_deadline", USER, me))
    entry = _entry(await api.get("/v1/timeline"), "deadline", yleistuki_id)
    assert entry["status"] == "done"

    # --- September: the revised housing allowance and a monthly income report --------------
    await _upload_and_review(api, steps, user_id, REVISED)
    (card,) = _deadline_cards(await api.get("/v1/now"))
    assert card["payload"]["due_date"] == "2026-10-23"
    revised_id = card["payload"]["deadline"]["id"]
    revised = ObjectRef(type=ObjectType.DEADLINE, id=UUID(revised_id))
    await api.command("track_deadline", {"deadline_id": revised_id})
    added = await api.command(
        "add_obligation",
        {
            "kind": ObligationKind.INCOME_REPORTING.value,
            "recurrence": "FREQ=MONTHLY;BYMONTHDAY=5",
            "first_due": REPORT_DUE.isoformat(),
        },
    )
    await steps.expect(user_id, ("track_deadline", USER, me), ("add_obligation", USER, me))
    (obligation_ref,) = [o for o in added["objects"] if o["type"] == "obligation"]
    report_id = obligation_ref["id"]
    report = ObjectRef(type=ObjectType.OBLIGATION, id=UUID(report_id))
    assert _plan(await _notifications(api, user_id, revised)) == sorted(
        [(lead, channel, at) for lead, at in REVISED_REMINDERS for channel in (IN_APP, EMAIL)],
        reverse=True,
    )
    assert _plan(await _notifications(api, user_id, report)) == sorted(
        [(lead, channel, at) for lead, at in REPORT_REMINDERS for channel in (IN_APP, EMAIL)],
        reverse=True,
    )
    # 14 and 7 days before the deadline.
    revised_due = date(2026, 10, 23)
    for lead, at in REVISED_REMINDERS[:2]:
        assert await _send_reminders(api, reminders, at) == 2
        await steps.expect(user_id, *SENT)
        (message,) = await mailbox.new()
        _check_email(
            message,
            mailbox.address,
            "Muistutus: Oikaisuvaatimuksen määräaika, 23.10.2026",
            DeadlineKind.RECONSIDERATION_REQUEST,
            revised_due,
            lead,
        )

    # He appeals and marks the deadline done: its last two reminders are cancelled.
    settable_clock(api).value = datetime(2026, 10, 16, 12, tzinfo=UTC)
    await api.command("complete_deadline", {"deadline_id": revised_id})
    await steps.expect(user_id, ("complete_deadline", USER, me))
    assert _statuses(await _notifications(api, user_id, revised)) == {
        (14, IN_APP): "sent",
        (14, EMAIL): "sent",
        (7, IN_APP): "sent",
        (7, EMAIL): "sent",
        (3, IN_APP): "cancelled",
        (3, EMAIL): "cancelled",
        (1, IN_APP): "cancelled",
        (1, EMAIL): "cancelled",
    }
    assert await _send_reminders(api, reminders, REVISED_REMINDERS[2][1]) == 0
    assert await mailbox.new() == []
    assert (await api.get("/v1/now"))["open_deadline_count"] == 0

    # The income report's four reminders, across the end of summer time (25.10.).
    for lead, at in REPORT_REMINDERS:
        assert await _send_reminders(api, reminders, at) == 2
        await steps.expect(user_id, *SENT)
        (shown,) = (await api.get("/v1/now"))["reminders"]
        assert (shown["about"], shown["lead_days"]) == (report.model_dump(mode="json"), lead)
        (message,) = await mailbox.new()
        _check_email(
            message,
            mailbox.address,
            "Muistutus: Tulojen ilmoittaminen, 5.11.2026",
            ObligationKind.INCOME_REPORTING,
            REPORT_DUE,
            lead,
        )
    assert set(_statuses(await _notifications(api, user_id, report)).values()) == {"sent"}

    # The day after, the daily job moves the report on to December, with new reminders.
    assert await _run_daily(api, datetime(2026, 11, 6, 3, tzinfo=UTC)) == 1
    await steps.expect(user_id, *DAILY)
    entry = _entry(await api.get("/v1/timeline"), "obligation", report_id)
    assert entry["due"]["value"] == "2026-12-05"
    assert entry["next_reminder_at"] == "2026-11-21T07:00:00Z"
    # Every email of the story, and no other.
    assert await mailbox.new() == []
    assert len(mailbox.seen) == 4 + 2 + 4
