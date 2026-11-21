"""GET /v1/now: inbox, coming up, benefit summary and drafts needing action."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, TODAY, Seeder, register, seed_case

from raindeer.commands._framework import CommandServices
from raindeer.domain.findings import (
    AgentProposalPayload,
    CalculationDiffersPayload,
    DeadlineFoundPayload,
    DocumentReviewPayload,
    IncomeLimitAtRiskPayload,
    PossibleEntitlementPayload,
    Severity,
    StudyAidGiveUpAction,
    StudyAidGiveUpMonth,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DocumentType, NotificationChannel
from raindeer.domain.models import Finding, Notification
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    BenefitStatus,
    DeadlineStatus,
    DecisionStatus,
    DraftStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
)
from raindeer.domain.values import Money
from raindeer.engines.deadlines.reminders import HELSINKI
from raindeer.queries.now import COMING_UP_LIMIT


async def _now(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[Seeder, Callable[[], Any]]:
    user_id = await register(services)
    sign_in(user_id)

    async def get() -> Any:
        response = await client.get("/v1/now")
        assert response.status_code == 200
        return response.json()

    return Seeder(services, user_id), get


def _entitlement() -> PossibleEntitlementPayload:
    return PossibleEntitlementPayload(
        benefit_code=BenefitCode.TOIMEENTULOTUKI, rules_version="rules-v0"
    )


async def test_a_seeded_case_file(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    case = await seed_case(services, user_id, "TEST-marker")
    sign_in(user_id)
    body = (await client.get("/v1/now")).json()

    assert body["today"] == TODAY.isoformat()
    assert {f["id"] for f in body["findings"]} == {str(f.id) for f in case.findings}
    assert body["open_deadline_count"] == 1
    assert [e["kind"] for e in body["coming_up"]] == ["obligation", "deadline", "draft_reply"]
    assert [b["benefit_code"] for b in body["benefits"]] == ["yleistuki", "housing_allowance"]
    assert body["expected_monthly_total"] == {
        "value": {"cents": 83_300 + 41_200, "currency": "EUR"},
        "provenance": "calculated",
    }
    assert [d["id"] for d in body["drafts_needing_action"]] == [str(case.drafts[0].id)]


async def test_the_inbox_holds_new_findings_most_severe_first_then_newest(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    old_info = await seed.finding(_entitlement())
    urgent = await seed.finding(_entitlement(), severity=Severity.URGENT)
    new_info = await seed.finding(_entitlement())
    attention = await seed.finding(_entitlement(), severity=Severity.ATTENTION)
    await seed.finding(_entitlement(), FindingStatus.ACCEPTED)
    await seed.finding(_entitlement(), FindingStatus.DISMISSED)

    findings = (await get())["findings"]

    assert [f["id"] for f in findings] == [
        str(urgent.id),
        str(attention.id),
        str(new_info.id),
        str(old_info.id),
    ]
    assert all(f["actions"] == ["accept_finding", "dismiss_finding"] for f in findings)


async def _seed_deadline_found(seed: Seeder, deadline_id: UUID) -> Finding:
    """A "deadline found" card that lists its deadline, as phase 4 must (task 1.7 notes)."""
    ref = ObjectRef(type=ObjectType.DEADLINE, id=deadline_id)
    payload = DeadlineFoundPayload(deadline=ref, due_date=date(2026, 10, 23))
    return await seed.finding(payload, related_objects=(ref,))


async def test_a_deadline_found_card_tracks_or_dismisses_its_deadline(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    deadline = await seed.deadline(DeadlineStatus.PROPOSED)
    await _seed_deadline_found(seed, deadline.id)

    (card,) = (await get())["findings"]

    assert card["actions"] == ["track_deadline", "dismiss_deadline"]
    assert card["actions_on"] == {"type": "deadline", "id": str(deadline.id)}

    # Following the card's action clears it (task 1.7), so the deadline is now coming up.
    result = await client.post(
        "/v1/commands/track_deadline",
        json={"deadline_id": card["actions_on"]["id"]},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert result.status_code == 200
    body = await get()
    assert body["findings"] == []
    assert [e["id"] for e in body["coming_up"]] == [str(deadline.id)]
    # Tracking scheduled its reminders: the first is 14 days before, 09:00 Helsinki (task 4.6).
    assert body["coming_up"][0]["next_reminder_at"] == "2026-10-09T06:00:00Z"


async def test_a_reviewed_decision_leaves_a_card_with_its_deadline_and_assumptions(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    document = await seed.document()
    decision = await seed.decision(document.id, status=DecisionStatus.PROPOSED)

    reviewed = await client.post(
        "/v1/commands/review_document",
        json={
            "document_id": str(document.id),
            "decisions": [{"decision_id": str(decision.id), "action": "confirm"}],
        },
        headers={"Idempotency-Key": str(new_id())},
    )
    assert reviewed.status_code == 200, reviewed.text

    (card,) = (await get())["findings"]
    payload = card["payload"]
    # Kela post, sent 16.9.2026 -> served 23.9. -> the letter's 30 days: Fri 23.10.2026, an
    # estimate while the sample names a reconsideration (task 4.3 notes).
    assert (payload["kind"], payload["due_date"]) == ("deadline_found", "2026-10-23")
    assert payload["assumptions"] == ["letter_period_only"]
    assert payload["source_decision"] == {"type": "decision", "id": str(decision.id)}
    assert card["severity"] == "attention"
    assert card["actions"] == ["track_deadline", "dismiss_deadline"]
    assert card["actions_on"] == payload["deadline"]

    tracked = await client.post(
        "/v1/commands/track_deadline",
        json={"deadline_id": payload["deadline"]["id"]},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert tracked.status_code == 200
    body = await get()
    assert body["findings"] == []
    (entry,) = body["coming_up"]
    assert entry["id"] == payload["deadline"]["id"]
    assert entry["assumptions"] == ["letter_period_only"]


def _at_risk(deadline_id: UUID) -> IncomeLimitAtRiskPayload:
    return IncomeLimitAtRiskPayload(
        year=2026,
        counted_total=Money(cents=1_800_000),
        limit=Money(cents=1_341_600),
        excess=Money(cents=458_400),
        recovered_months=(date(2026, 12, 1),),
        recovery_total=Money(cents=10_750),
        give_up=(
            StudyAidGiveUpMonth(
                month=date(2026, 12, 1), aid=Money(cents=10_000), action=StudyAidGiveUpAction.CANCEL
            ),
        ),
        return_by=date(2027, 4, 30),
        deadline=ObjectRef(type=ObjectType.DEADLINE, id=deadline_id),
        rules_version="2026-11-21",
    )


async def test_an_income_limit_card_tracks_or_dismisses_its_return_deadline(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    deadline = await seed.deadline(DeadlineStatus.PROPOSED, due_date=date(2027, 4, 30))
    ref = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    await seed.finding(_at_risk(deadline.id), severity=Severity.ATTENTION, related_objects=(ref,))

    (card,) = (await get())["findings"]

    assert card["kind"] == "income_limit_at_risk"
    assert card["payload"]["excess"] == {"cents": 458_400, "currency": "EUR"}
    assert card["payload"]["return_by"] == "2027-04-30"
    assert card["payload"]["give_up"][0]["action"] == "cancel"
    assert card["actions"] == ["track_deadline", "dismiss_deadline"]
    assert card["actions_on"] == {"type": "deadline", "id": str(deadline.id)}

    # Tracking the deadline answers the card, as for a deadline found.
    result = await client.post(
        "/v1/commands/track_deadline",
        json={"deadline_id": str(deadline.id)},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert result.status_code == 200
    body = await get()
    assert body["findings"] == []
    assert [e["id"] for e in body["coming_up"]] == [str(deadline.id)]


async def test_an_income_limit_card_without_a_proposed_deadline_is_cleared_as_a_finding(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    deadline = await seed.deadline(DeadlineStatus.TRACKED)
    finding = await seed.finding(_at_risk(deadline.id))

    (card,) = (await get())["findings"]

    assert card["actions"] == ["accept_finding", "dismiss_finding"]
    assert card["actions_on"] == {"type": "finding", "id": str(finding.id)}


@pytest.mark.parametrize("status", [DeadlineStatus.TRACKED, DeadlineStatus.DISMISSED, None])
async def test_a_deadline_found_card_without_a_proposed_deadline_is_cleared_as_a_finding(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: DeadlineStatus | None,
) -> None:
    # A card left over after its deadline was resolved, or about a deadline that isn't there.
    seed, get = await _now(services, sign_in, client)
    deadline_id = new_id() if status is None else (await seed.deadline(status)).id
    finding = await _seed_deadline_found(seed, deadline_id)

    (card,) = (await get())["findings"]

    assert card["actions"] == ["accept_finding", "dismiss_finding"]
    assert card["actions_on"] == {"type": "finding", "id": str(finding.id)}


async def test_an_agent_proposal_is_shown_without_its_stored_input(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    await seed.finding(
        AgentProposalPayload(
            agent="test_agent", command="confirm_fact", input={"fact_id": "TEST-input"}
        )
    )

    (finding,) = (await get())["findings"]

    assert finding["kind"] == "agent_proposal"
    assert finding["payload"] == {
        "kind": "agent_proposal",
        "agent": "test_agent",
        "command": "confirm_fact",
    }
    assert "TEST-input" not in str(finding)


async def test_a_findings_text_and_payload_are_passed_on(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    finding = await seed.finding(
        PossibleEntitlementPayload(
            benefit_code=BenefitCode.TOIMEENTULOTUKI,
            estimated_monthly=Money(cents=18_000),
            rules_version="rules-v0",
        ),
        title="TEST title",
        body="TEST body",
    )

    (item,) = (await get())["findings"]

    assert item == {
        "id": str(finding.id),
        "kind": "possible_entitlement",
        "severity": "info",
        "payload": {
            "kind": "possible_entitlement",
            "benefit_code": "toimeentulotuki",
            "estimated_monthly": {"cents": 18_000, "currency": "EUR"},
            "rules_version": "rules-v0",
        },
        "title": "TEST title",
        "body": "TEST body",
        "related_objects": [],
        "created_at": NOW.isoformat().replace("+00:00", "Z"),
        "actions": ["accept_finding", "dismiss_finding"],
        "actions_on": {"type": "finding", "id": str(finding.id)},
    }


async def test_coming_up_holds_tracked_deadlines_obligations_and_awaited_replies(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    yesterday, tomorrow = TODAY - timedelta(days=1), TODAY + timedelta(days=1)
    overdue = await seed.deadline(DeadlineStatus.TRACKED, due_date=yesterday)
    tracked = await seed.deadline(DeadlineStatus.TRACKED, due_date=TODAY + timedelta(days=20))
    for status in (DeadlineStatus.PROPOSED, DeadlineStatus.DONE, DeadlineStatus.MISSED):
        await seed.deadline(status, due_date=tomorrow)
    await seed.deadline(DeadlineStatus.DISMISSED, due_date=tomorrow)
    obligation = await seed.obligation(next_due=TODAY)
    await seed.obligation(next_due=yesterday)
    await seed.obligation(next_due=tomorrow, status=ObligationStatus.ENDED)
    await seed.obligation(next_due=None)
    submitted = await seed.draft(DraftStatus.SUBMITTED, reply_due=tomorrow)
    awaiting = await seed.draft(DraftStatus.AWAITING, reply_due=TODAY + timedelta(days=5))
    await seed.draft(DraftStatus.AWAITING, reply_due=yesterday)
    await seed.draft(DraftStatus.ANSWERED, reply_due=tomorrow)

    body = await get()

    assert [e["id"] for e in body["coming_up"]] == [
        str(overdue.id),
        str(obligation.id),
        str(submitted.id),
        str(awaiting.id),
        str(tracked.id),
    ]
    assert body["coming_up"][0]["due"] == {
        "value": yesterday.isoformat(),
        "provenance": "calculated",
        "days_remaining": -1,
    }
    assert body["open_deadline_count"] == 2


async def test_coming_up_is_capped_but_the_deadline_count_is_not(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    count = COMING_UP_LIMIT + 2
    deadlines = [
        await seed.deadline(DeadlineStatus.TRACKED, due_date=TODAY + timedelta(days=n))
        for n in range(count)
    ]

    body = await get()

    assert [e["id"] for e in body["coming_up"]] == [str(d.id) for d in deadlines[:COMING_UP_LIMIT]]
    assert body["open_deadline_count"] == count


async def test_a_calculation_differs_card_has_the_finding_card_shape(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    document = await seed.document()
    decision = await seed.decision(document.id)
    ref = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    finding = await seed.finding(
        CalculationDiffersPayload(
            decision=ref,
            benefit_code=BenefitCode.HOUSING_ALLOWANCE,
            decision_amount=Money(cents=41_200),
            calculated_amount=Money.zero(),
            month=date(2026, 9, 1),
            rules_version="rules-v0",
        ),
        related_objects=(ref,),
    )

    (item,) = (await get())["findings"]

    # System findings carry no model text; the card is rendered from kind and payload.
    assert item == {
        "id": str(finding.id),
        "kind": "calculation_differs",
        "severity": "info",
        "payload": {
            "kind": "calculation_differs",
            "decision": {"type": "decision", "id": str(decision.id)},
            "benefit_code": "housing_allowance",
            "decision_amount": {"cents": 41_200, "currency": "EUR"},
            "calculated_amount": {"cents": 0, "currency": "EUR"},
            "per_day": False,
            "month": "2026-09-01",
            "rules_version": "rules-v0",
        },
        "title": None,
        "body": None,
        "related_objects": [{"type": "decision", "id": str(decision.id)}],
        "created_at": NOW.isoformat().replace("+00:00", "Z"),
        "actions": ["accept_finding", "dismiss_finding"],
        "actions_on": {"type": "finding", "id": str(finding.id)},
    }


async def test_benefit_summary_lists_only_the_benefits_that_exist(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    assert (await get())["benefits"] == []
    await seed.benefit(benefit_code=BenefitCode.HOUSING_ALLOWANCE)

    body = await get()

    assert [b["benefit_code"] for b in body["benefits"]] == ["housing_allowance"]
    # The summary has no trace: that is the Benefits view's.
    assert set(body["benefits"][0]) == {"id", "benefit_code", "status", "amount_monthly"}


async def test_benefit_summary_and_expected_total(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    await seed.benefit(benefit_code=BenefitCode.YLEISTUKI, amount_monthly=Money(cents=83_300))
    await seed.benefit(
        benefit_code=BenefitCode.HOUSING_ALLOWANCE,
        status=BenefitStatus.CHANGED,
        amount_monthly=Money(cents=41_200),
    )
    await seed.benefit(
        benefit_code=BenefitCode.TOIMEENTULOTUKI,
        status=BenefitStatus.MAYBE_ELIGIBLE,
        amount_monthly=Money(cents=18_000),
    )
    await seed.benefit(
        benefit_code=BenefitCode.OTHER, status=BenefitStatus.ENDED, amount_monthly=None
    )

    body = await get()

    def amount(cents: int, provenance: str) -> dict[str, Any]:
        return {"value": {"cents": cents, "currency": "EUR"}, "provenance": provenance}

    assert [(b["benefit_code"], b["status"], b["amount_monthly"]) for b in body["benefits"]] == [
        ("yleistuki", "paid", amount(83_300, "calculated")),
        ("housing_allowance", "changed", amount(41_200, "calculated")),
        ("toimeentulotuki", "maybe_eligible", amount(18_000, "estimated")),
        ("other", "ended", None),
    ]
    # Maybe-eligible and ended benefits aren't expected income.
    assert body["expected_monthly_total"]["value"]["cents"] == 124_500


async def test_unreviewed_and_dismissed_decisions_leave_the_totals_alone(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    await seed.benefit(benefit_code=BenefitCode.YLEISTUKI, amount_monthly=Money(cents=83_300))
    document = await seed.document()
    for status in (DecisionStatus.PROPOSED, DecisionStatus.DISMISSED):
        await seed.decision(
            document.id,
            benefit=BenefitCode.HOUSING_ALLOWANCE,
            amount=Money(cents=99_900),
            status=status,
        )

    body = await get()

    assert [b["benefit_code"] for b in body["benefits"]] == ["yleistuki"]
    assert body["expected_monthly_total"]["value"]["cents"] == 83_300


async def test_a_document_review_card_points_at_its_document(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    document = ObjectRef(type=ObjectType.DOCUMENT, id=new_id())
    payload = DocumentReviewPayload(
        document=document,
        document_type=DocumentType.KELA_DECISION,
        values_to_check=7,
        values_missing=2,
    )
    await seed.finding(payload, related_objects=(document,))

    (card,) = (await get())["findings"]

    assert card["payload"] == {
        "kind": "document_review",
        "document": {"type": "document", "id": str(document.id)},
        "document_type": "kela_decision",
        "values_to_check": 7,
        "values_missing": 2,
    }
    # Only review_document (task 3.12) resolves it: no accept or dismiss on the card.
    assert card["actions"] == []
    assert card["actions_on"] == {"type": "document", "id": str(document.id)}


async def test_no_expected_total_without_a_paid_amount(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    await seed.benefit(amount_monthly=None)
    await seed.benefit(status=BenefitStatus.MAYBE_ELIGIBLE, amount_monthly=Money(cents=100))

    assert (await get())["expected_monthly_total"] is None


async def test_drafts_needing_action_are_drafting_and_ready_ones(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    drafting = await seed.draft(DraftStatus.DRAFTING)
    ready = await seed.draft(DraftStatus.READY, updated_at=NOW + timedelta(minutes=1))
    for status in (DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED):
        await seed.draft(status)

    drafts = (await get())["drafts_needing_action"]

    assert drafts == [
        {
            "id": str(ready.id),
            "type": "reconsideration_request",
            "status": "ready",
            "updated_at": (NOW + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        },
        {
            "id": str(drafting.id),
            "type": "reconsideration_request",
            "status": "drafting",
            "updated_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    ]


async def _reminder(
    seed: Seeder,
    about: ObjectRef,
    due: date,
    lead_days: int,
    status: NotificationStatus = NotificationStatus.SENT,
    channel: NotificationChannel = NotificationChannel.IN_APP,
) -> Notification:
    """The reminder `lead_days` before `due` at 09:00 Helsinki, sent at its time."""
    send_at = datetime.combine(due - timedelta(days=lead_days), time(9), HELSINKI).astimezone(UTC)
    sent_at = send_at if status is NotificationStatus.SENT else None
    return await seed.notification(
        about, send_at, lead_days=lead_days, status=status, channel=channel, sent_at=sent_at
    )


def _about(type: ObjectType, id: UUID) -> ObjectRef:
    return ObjectRef(type=type, id=id)


async def test_reminders_are_the_latest_sent_in_app_one_per_open_object(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    in_7_days, in_2_days = TODAY + timedelta(days=7), TODAY + timedelta(days=2)
    deadline = await seed.deadline(DeadlineStatus.TRACKED, due_date=in_7_days)
    deadline_ref = _about(ObjectType.DEADLINE, deadline.id)
    await _reminder(seed, deadline_ref, in_7_days, 14)
    latest = await _reminder(seed, deadline_ref, in_7_days, 7)
    # Neither an email, nor one not sent yet, nor a cancelled one.
    await _reminder(seed, deadline_ref, in_7_days, 7, channel=NotificationChannel.EMAIL)
    await _reminder(seed, deadline_ref, in_7_days, 3, NotificationStatus.SCHEDULED)
    await _reminder(seed, deadline_ref, in_7_days, 1, NotificationStatus.CANCELLED)
    obligation = await seed.obligation(next_due=in_2_days)
    obligation_reminder = await _reminder(
        seed, _about(ObjectType.OBLIGATION, obligation.id), in_2_days, 3
    )

    reminders = (await get())["reminders"]

    assert reminders == [
        {
            "id": str(obligation_reminder.id),
            "about": {"type": "obligation", "id": str(obligation.id)},
            "due": {
                "value": in_2_days.isoformat(),
                "provenance": "calculated",
                "days_remaining": 2,
            },
            "lead_days": 3,
            "sent_at": "2026-09-28T06:00:00Z",
        },
        {
            "id": str(latest.id),
            "about": {"type": "deadline", "id": str(deadline.id)},
            "due": {
                "value": in_7_days.isoformat(),
                "provenance": "calculated",
                "days_remaining": 7,
            },
            "lead_days": 7,
            "sent_at": "2026-09-29T06:00:00Z",
        },
    ]


async def test_no_reminder_for_an_object_no_longer_open_or_a_past_occurrence(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _now(services, sign_in, client)
    due = TODAY + timedelta(days=3)
    for status in (
        DeadlineStatus.PROPOSED,
        DeadlineStatus.DONE,
        DeadlineStatus.MISSED,
        DeadlineStatus.DISMISSED,
    ):
        deadline = await seed.deadline(status, due_date=due)
        await _reminder(seed, _about(ObjectType.DEADLINE, deadline.id), due, 7)
    ended = await seed.obligation(next_due=due, status=ObligationStatus.ENDED)
    await _reminder(seed, _about(ObjectType.OBLIGATION, ended.id), due, 7)
    # Advanced to its next occurrence: the reminder was for the date before.
    advanced = await seed.obligation(next_due=TODAY + timedelta(days=30))
    await _reminder(seed, _about(ObjectType.OBLIGATION, advanced.id), TODAY, 1)
    # A deadline gone from the case file.
    await _reminder(seed, _about(ObjectType.DEADLINE, new_id()), due, 7)

    assert (await get())["reminders"] == []
