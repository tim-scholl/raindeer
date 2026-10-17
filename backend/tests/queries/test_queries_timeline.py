"""GET /v1/timeline: deadlines, obligations and draft reply dates by date, with days remaining
counted on the Helsinki date."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import TODAY, FixedClock, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import NotificationChannel, ObligationKind
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DeadlineStatus,
    DraftStatus,
    NotificationStatus,
    ObligationStatus,
)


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
