"""GET /v1/timeline: deadlines, obligations and draft reply dates by date, with days remaining
counted on the Helsinki date; decisions and received documents as past events (task 10.7)."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import TODAY, FixedClock, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    Authority,
    BenefitCode,
    DecisionField,
    DocumentType,
    NotificationChannel,
    ObligationKind,
)
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    NotificationStatus,
    ObligationStatus,
)
from raindeer.evals.seed import load_persona, seed_persona


async def _timeline(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[Seeder, Callable[[], Any]]:
    user_id = await register(services)
    sign_in(user_id)

    async def get() -> Any:
        response = await client.get("/v1/timeline")
        assert response.status_code == 200
        return response.json()

    return Seeder(services, user_id), get


async def _command(client: httpx.AsyncClient, command: str, deadline_id: UUID) -> None:
    response = await client.post(
        f"/v1/commands/{command}",
        json={"deadline_id": str(deadline_id)},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 200


async def test_entries_are_sorted_by_date_then_kind(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    day = date(2026, 10, 15)
    reply = await seed.draft(DraftStatus.AWAITING, reply_due=day)
    obligation = await seed.obligation(next_due=day)
    deadline = await seed.deadline(due_date=day)
    earlier = await seed.draft(DraftStatus.ANSWERED, reply_due=date(2026, 9, 1))

    entries = (await get())["entries"]

    assert [e["id"] for e in entries] == [
        str(earlier.id),
        str(deadline.id),
        str(obligation.id),
        str(reply.id),
    ]


async def test_entry_shapes(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    document = await seed.document()
    decision = await seed.decision(document.id)
    deadline = await seed.deadline(
        DeadlineStatus.PROPOSED, due_date=date(2026, 10, 23), source_decision_id=decision.id
    )
    source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    obligation = await seed.obligation(next_due=date(2026, 10, 1), source=source)
    draft = await seed.draft(DraftStatus.SUBMITTED, reply_due=date(2026, 10, 2))

    entries = (await get())["entries"]

    assert entries == [
        {
            "kind": "obligation",
            "id": str(obligation.id),
            "obligation_kind": ObligationKind.JOB_APPLICATIONS.value,
            "recurrence": "FREQ=MONTHLY;BYMONTHDAY=-1",
            "due": {"value": "2026-10-01", "provenance": "calculated", "days_remaining": 2},
            "source": {"type": "decision", "id": str(decision.id)},
            "next_reminder_at": None,
        },
        {
            "kind": "draft_reply",
            "id": str(draft.id),
            "draft_type": "reconsideration_request",
            "status": "submitted",
            "due": {"value": "2026-10-02", "provenance": "calculated", "days_remaining": 3},
        },
        {
            "kind": "deadline",
            "id": str(deadline.id),
            "deadline_kind": "reconsideration_request",
            "status": "proposed",
            "due": {"value": "2026-10-23", "provenance": "calculated", "days_remaining": 24},
            "source_decision_id": str(decision.id),
            # Seeded without the engine's inputs: no assumptions stored.
            "assumptions": [],
            # Proposed: reminders wait for "Track" (ADR-0019).
            "next_reminder_at": None,
            "actions": ["track_deadline", "dismiss_deadline"],
        },
    ]


async def test_a_tracked_deadline_shows_its_next_reminder(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    deadline = await seed.deadline(DeadlineStatus.PROPOSED, due_date=date(2026, 10, 23))

    await _command(client, "track_deadline", deadline.id)

    # 14 days before, at 09:00 Helsinki summer time.
    (entry,) = (await get())["entries"]
    assert entry["next_reminder_at"] == "2026-10-09T06:00:00Z"

    await _command(client, "complete_deadline", deadline.id)

    (entry,) = (await get())["entries"]
    assert (entry["status"], entry["next_reminder_at"]) == ("done", None)


async def test_an_added_obligation_shows_its_next_reminder(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    _, get = await _timeline(services, sign_in, client)
    body = {
        "kind": "job_applications",
        "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
        "first_due": "2026-10-15",
    }
    headers = {"Idempotency-Key": str(new_id())}
    response = await client.post("/v1/commands/add_obligation", json=body, headers=headers)
    assert response.status_code == 200

    # 14 days before, at 09:00 Helsinki summer time.
    (entry,) = (await get())["entries"]
    assert (entry["kind"], entry["next_reminder_at"]) == ("obligation", "2026-10-01T06:00:00Z")

    response = await client.post(
        "/v1/commands/end_obligation",
        json={"obligation_id": entry["id"]},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 200
    # Ended: off the timeline.
    assert (await get())["entries"] == []


async def test_the_next_reminder_is_the_earliest_still_scheduled(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    deadline = await seed.deadline()
    other = await seed.deadline(due_date=date(2026, 10, 24))
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    earliest = datetime(2026, 10, 9, 6, 0, tzinfo=UTC)
    await seed.notification(
        about, earliest, sent_at=earliest, status=NotificationStatus.SENT, lead_days=14
    )
    await seed.notification(
        about, earliest, channel=NotificationChannel.EMAIL, status=NotificationStatus.CANCELLED
    )
    await seed.notification(about, datetime(2026, 10, 20, 6, 0, tzinfo=UTC), lead_days=3)
    # One whose time has come but that the worker hasn't sent yet still counts.
    await seed.notification(about, datetime(2026, 10, 16, 6, 0, tzinfo=UTC))
    # Same id, another type: not this deadline's.
    await seed.notification(
        ObjectRef(type=ObjectType.OBLIGATION, id=deadline.id), datetime(2026, 10, 1, tzinfo=UTC)
    )

    entries = (await get())["entries"]

    assert [(e["id"], e["next_reminder_at"]) for e in entries] == [
        (str(deadline.id), "2026-10-16T06:00:00Z"),
        (str(other.id), None),
    ]


@pytest.mark.parametrize(
    ("status", "shown", "actions"),
    [
        # A proposed deadline offers its own actions, also without an inbox card (task 1.7).
        (DeadlineStatus.PROPOSED, True, ["track_deadline", "dismiss_deadline"]),
        (DeadlineStatus.TRACKED, True, ["complete_deadline", "dismiss_deadline"]),
        (DeadlineStatus.DONE, True, []),
        (DeadlineStatus.MISSED, True, ["complete_deadline"]),
        (DeadlineStatus.DISMISSED, False, None),
    ],
)
async def test_deadlines_by_status(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: DeadlineStatus,
    shown: bool,
    actions: list[str] | None,
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    await seed.deadline(status)

    entries = (await get())["entries"]

    assert [e["actions"] for e in entries] == ([actions] if shown else [])


async def test_only_active_obligations_with_a_date_and_drafts_with_a_reply_date(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    active = await seed.obligation()
    await seed.obligation(status=ObligationStatus.ENDED)
    await seed.obligation(next_due=None)
    replies = [
        await seed.draft(status, reply_due=date(2026, 11, 1))
        for status in (DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED)
    ]
    await seed.draft(DraftStatus.DRAFTING)

    entries = (await get())["entries"]

    assert [e["id"] for e in entries] == [str(active.id), *(str(d.id) for d in replies)]


async def test_overdue_entries_have_negative_days(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    await seed.deadline(due_date=date(2026, 9, 19))

    body = await get()

    assert body["today"] == TODAY.isoformat()
    assert body["entries"][0]["due"]["days_remaining"] == -10


@pytest.mark.parametrize(
    ("now", "today", "days_remaining"),
    [
        # 01:30 on 1 October in Helsinki (UTC+3) while UTC still says 30 September.
        (datetime(2026, 9, 30, 22, 30, tzinfo=UTC), "2026-10-01", 0),
        # 23:59 on 30 September in Helsinki.
        (datetime(2026, 9, 30, 20, 59, tzinfo=UTC), "2026-09-30", 1),
        # After the change to winter time (UTC+2): 00:30 on 1 December in Helsinki.
        (datetime(2026, 11, 30, 22, 30, tzinfo=UTC), "2026-12-01", -61),
    ],
)
async def test_days_remaining_count_from_the_helsinki_date(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    clock: FixedClock,
    now: datetime,
    today: str,
    days_remaining: int,
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    await seed.deadline(due_date=date(2026, 10, 1))
    clock.value = now

    body = await get()

    assert body["today"] == today
    assert body["entries"][0]["due"]["days_remaining"] == days_remaining


# --- past events: decisions and received documents (task 10.7) ---------------------------------


def _received(day: date) -> datetime:
    """Noon in Helsinki on `day`, so the date is the same in UTC."""
    return datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)


async def test_events_are_sorted_by_date_then_decision_before_document(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    payslip = await seed.document(
        type=DocumentType.PAYSLIP, received_at=_received(date(2026, 9, 20))
    )
    letter = await seed.document(received_at=_received(date(2026, 9, 16)))
    decision = await seed.decision(letter.id, decision_date=date(2026, 9, 16))
    older = await seed.decision(
        letter.id, decision_date=date(2026, 8, 3), status=DecisionStatus.SUPERSEDED
    )

    events = (await get())["events"]

    assert [(e["kind"], e["id"]) for e in events] == [
        ("decision", str(older.id)),
        # The same day: the decision before the document that brought it.
        ("decision", str(decision.id)),
        ("document", str(letter.id)),
        ("document", str(payslip.id)),
    ]


async def test_event_shapes(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    document = await seed.document(received_at=_received(date(2026, 9, 18)))
    decision = await seed.decision(
        document.id,
        authority=Authority.EMPLOYMENT_SERVICES,
        benefit=BenefitCode.YLEISTUKI,
        decision_date=date(2026, 9, 10),
    )
    corrected = await seed.decision(
        document.id,
        decision_date=date(2026, 9, 11),
        corrected_fields=(DecisionField.DECISION_DATE,),
    )
    failed = await seed.document(
        type=DocumentType.RECEIPT,
        status=DocumentStatus.FAILED,
        failure_reason=DocumentFailureReason.UNSUPPORTED_TYPE,
        received_at=_received(date(2026, 9, 25)),
    )

    events = (await get())["events"]

    assert events == [
        {
            "kind": "decision",
            "id": str(decision.id),
            "document_id": str(document.id),
            "decision_date": {"value": "2026-09-10", "provenance": "document"},
            "authority": "employment_services",
            "benefit": "yleistuki",
            "status": "active",
        },
        {
            "kind": "decision",
            "id": str(corrected.id),
            "document_id": str(document.id),
            # Corrected in the review: told by the user, not read (ADR-0016).
            "decision_date": {"value": "2026-09-11", "provenance": "user"},
            "authority": "kela",
            "benefit": "housing_allowance",
            "status": "active",
        },
        {
            "kind": "document",
            "id": str(document.id),
            "document_type": "kela_decision",
            "status": "extracted",
            "failure_reason": None,
            "received_on": "2026-09-18",
        },
        {
            # A type intake doesn't read was still received.
            "kind": "document",
            "id": str(failed.id),
            "document_type": "receipt",
            "status": "failed",
            "failure_reason": "unsupported_type",
            "received_on": "2026-09-25",
        },
    ]


async def test_only_decisions_in_force_are_events(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    document = await seed.document()
    active = await seed.decision(document.id, decision_date=date(2026, 9, 1))
    superseded = await seed.decision(
        document.id, decision_date=date(2026, 8, 1), status=DecisionStatus.SUPERSEDED
    )
    # Not reviewed yet, so its date isn't either; the review may ask for it (ADR-0016).
    await seed.decision(document.id, decision_date=None, status=DecisionStatus.PROPOSED)
    await seed.decision(document.id, decision_date=date(2026, 9, 2), status=DecisionStatus.PROPOSED)
    await seed.decision(
        document.id, decision_date=date(2026, 9, 3), status=DecisionStatus.DISMISSED
    )

    events = (await get())["events"]

    assert [(e["kind"], e["id"]) for e in events] == [
        ("decision", str(superseded.id)),
        ("decision", str(active.id)),
        # The proposed and dismissed decisions' document is still on it.
        ("document", str(document.id)),
    ]


@pytest.mark.parametrize(
    ("received_at", "received_on"),
    [
        # 01:30 on 1 October in Helsinki (UTC+3) while UTC still says 30 September.
        (datetime(2026, 9, 30, 22, 30, tzinfo=UTC), "2026-10-01"),
        # 23:59 on 30 September in Helsinki.
        (datetime(2026, 9, 30, 20, 59, tzinfo=UTC), "2026-09-30"),
        # Winter time (UTC+2): 00:30 on 1 December in Helsinki.
        (datetime(2026, 11, 30, 22, 30, tzinfo=UTC), "2026-12-01"),
    ],
)
async def test_a_document_is_received_on_the_helsinki_date(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    received_at: datetime,
    received_on: str,
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    await seed.document(received_at=received_at)

    (event,) = (await get())["events"]

    assert event["received_on"] == received_on


async def test_another_users_events_never_appear(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    other = Seeder(services, await register(services))
    theirs = await other.document()
    await other.decision(theirs.id)
    mine = await seed.document()

    events = (await get())["events"]

    assert [e["id"] for e in events] == [str(mine.id)]


async def test_events_leave_the_entries_as_they_are(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _timeline(services, sign_in, client)
    document = await seed.document()
    decision = await seed.decision(document.id)
    deadline = await seed.deadline(source_decision_id=decision.id)

    body = await get()

    assert [e["id"] for e in body["entries"]] == [str(deadline.id)]
    assert [e["kind"] for e in body["events"]] == ["decision", "document"]


async def test_a_seeded_personas_events_in_order(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}"))

    events = (await client.get("/v1/timeline")).json()["events"]

    assert [
        (
            e["kind"],
            e.get("document_type") or e.get("benefit"),
            e.get("received_on") or e["decision_date"]["value"],
            e["status"],
        )
        for e in events
    ] == [
        ("document", "rental_agreement", "2026-04-20", "reviewed"),
        ("decision", "yleistuki", "2026-05-08", "active"),
        ("document", "kela_decision", "2026-05-12", "reviewed"),
        ("document", "payslip", "2026-08-14", "reviewed"),
        # The housing allowance letter's two rows, each a decision.
        ("decision", "housing_allowance", "2026-09-15", "active"),
        ("decision", "housing_allowance", "2026-09-15", "active"),
        # The same day as the decisions: after them.
        ("document", "payslip", "2026-09-15", "reviewed"),
        ("document", "kela_decision", "2026-09-17", "reviewed"),
        ("document", "invoice", "2026-09-24", "reviewed"),
        # Classified, not read (ADR-0016): received all the same.
        ("document", "employment_services_letter", "2026-10-01", "failed"),
        ("document", "incomes_register_extract", "2026-10-02", "reviewed"),
        ("document", "receipt", "2026-10-03", "failed"),
    ]
