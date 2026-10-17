"""review_document proposes the appeal deadline of each letter it confirms (ADR-0018, task 4.5).

The engine gives the date; the review leaves one `proposed` deadline per letter and a
`deadline_found` card, and the user tracks or dismisses it. Values are TEST values; the golden
letters' dates are the ones the rules table gives (`tests/engines/deadlines/cases/golden.yaml`).
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
import structlog
from command_support import (
    KELA_PAYLOAD,
    SeededReview,
    read_deadlines,
    read_decisions,
    read_findings,
    register,
    seed_decision,
    seed_review,
)

from raindeer.commands._framework import Actor, CommandResult, CommandServices, dispatch
from raindeer.domain.findings import DeadlineFoundPayload, FindingKind, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineAssumption, DeadlineKind, DocumentType
from raindeer.domain.models import Decision, Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus, FindingStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.engines.deadlines.rules import TABLE_VERSION

KELA = DocumentType.KELA_DECISION
_ONE_ROW = KELA_PAYLOAD["periods"][:1]
_SENT = DeadlineAssumption.SENT_DATE_FROM_DECISION_DATE
_SHORTEST = DeadlineAssumption.SHORTEST_DELIVERY
_LETTER = DeadlineAssumption.LETTER_PERIOD_ONLY
_RECONSIDERATION = {"type": "reconsideration", "recipient": "TEST Kela", "period_days": 30}

# The golden letters' fields as reviewed (evals/golden/extraction), the row count, and what the
# signed-off table gives (task 4.3): due date, window rule and assumptions.
GOLDEN: dict[str, tuple[dict[str, Any], int, date, str, tuple[DeadlineAssumption, ...]]] = {
    "aleksi-housing-allowance-revised": (
        {"decision_date": "2026-09-15", "sent_date": "2026-09-16", "delivery_method": "electronic"},
        2,
        date(2026, 10, 23),
        "appeal.letter_period",
        (_LETTER,),
    ),
    "sanna-housing-allowance": (
        {"decision_date": "2026-09-04", "sent_date": "2026-09-04", "delivery_method": "post"},
        1,
        date(2026, 10, 12),
        "appeal.letter_period",
        (_LETTER,),
    ),
    "mikael-bostadsbidrag": (
        {"decision_date": "2026-06-11", "sent_date": "2026-06-12", "delivery_method": "post"},
        1,
        date(2026, 7, 20),
        "appeal.letter_period",
        (_LETTER,),
    ),
    "aleksi-yleistuki": (
        {
            "benefit": "yleistuki",
            "decision_date": "2026-05-08",
            "sent_date": None,
            "delivery_method": "post",
        },
        1,
        date(2026, 6, 15),
        "appeal.letter_period",
        (_SENT, _LETTER),
    ),
    "jari-toimeentulotuki": (
        {
            "benefit": "toimeentulotuki",
            "decision_date": "2026-09-28",
            "sent_date": "2026-09-29",
            "delivery_method": None,
        },
        1,
        date(2026, 10, 29),
        "appeal.kela.toimeentulotuki.reconsideration",
        (_SHORTEST,),
    ),
}


def _decision(decision: Decision, action: str = "confirm", **corrections: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {"decision_id": str(decision.id), "action": action}
    if corrections:
        answer["corrections"] = [{"field": f, "value": v} for f, v in corrections.items()]
    return answer


def _answers(seeded: SeededReview, *decisions: dict[str, Any]) -> dict[str, Any]:
    answers = decisions or tuple(_decision(d) for d in seeded.decisions)
    return {"document_id": str(seeded.document.id), "decisions": list(answers)}


async def _run(
    services: CommandServices,
    user_id: UUID,
    name: str,
    input: dict[str, Any],
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        name,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _ref(type: ObjectType, id: UUID) -> ObjectRef:
    return ObjectRef(type=type, id=id)


def _cards(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.kind is FindingKind.DEADLINE_FOUND]


def _set_today(services: CommandServices, day: date) -> None:
    # Midday in Helsinki: the engine is given the Helsinki date (ADR-0018).
    services.clock.value = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)  # type: ignore[attr-defined]


@pytest.mark.parametrize("letter", list(GOLDEN))
async def test_a_golden_decision_gets_one_proposed_deadline_and_one_card(
    services: CommandServices, letter: str
) -> None:
    fields, rows, due_date, rule_id, assumptions = GOLDEN[letter]
    user_id = await register(services)
    payload = {
        **KELA_PAYLOAD,
        "appeal": _RECONSIDERATION,
        "periods": KELA_PAYLOAD["periods"][:rows],
        **fields,
    }
    seeded = await seed_review(services, user_id, KELA, payload)
    assert len(seeded.decisions) == rows
    _set_today(services, date.fromisoformat(fields["decision_date"]))

    reviewed = await _run(services, user_id, "review_document", _answers(seeded))

    # One letter, one deadline: its source is the row in force last (the latest-starting one).
    source = seeded.decisions[-1]
    (deadline,) = await read_deadlines(services, user_id)
    assert (deadline.status, deadline.kind) == (
        DeadlineStatus.PROPOSED,
        DeadlineKind.RECONSIDERATION_REQUEST,
    )
    assert (deadline.due_date, deadline.rule_id) == (due_date, rule_id)
    assert deadline.source_decision_id == source.id
    assert deadline.origin_event_id == reviewed.event_id
    assert deadline.rule_inputs["table_version"] == TABLE_VERSION
    assert deadline.rule_inputs["assumptions"] == [a.value for a in assumptions]

    (card,) = _cards(await read_findings(services, user_id))
    deadline_ref = _ref(ObjectType.DEADLINE, deadline.id)
    assert card.payload == DeadlineFoundPayload(
        deadline=deadline_ref,
        due_date=due_date,
        source_decision=_ref(ObjectType.DECISION, source.id),
        assumptions=assumptions,
    )
    assert (card.status, card.severity) == (FindingStatus.NEW, Severity.ATTENTION)
    assert set(card.related_objects) == {
        deadline_ref,
        *(_ref(ObjectType.DECISION, d.id) for d in seeded.decisions),
    }
    assert ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status="proposed") in (
        reviewed.objects
    )
    assert ResultRef(type=ObjectType.FINDING, id=card.id, status="new") in reviewed.objects


async def test_rows_of_one_letter_share_the_earliest_deadline(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    # The user gives the first row an earlier sending date: that row's date is the earlier one.
    await _run(
        services,
        user_id,
        "review_document",
        _answers(seeded, _decision(first, sent_date="2026-09-14"), _decision(second)),
    )

    (deadline,) = await read_deadlines(services, user_id)
    # Kela post, sent Mon 14.9.2026 -> served Mon 21.9. -> 30 days: Wed 21.10.2026 (the second
    # row, sent 15.9., would give Thu 22.10.).
    assert (deadline.due_date, deadline.source_decision_id) == (date(2026, 10, 21), first.id)
    (card,) = _cards(await read_findings(services, user_id))
    assert set(card.related_objects) == {
        _ref(ObjectType.DEADLINE, deadline.id),
        _ref(ObjectType.DECISION, first.id),
        _ref(ObjectType.DECISION, second.id),
    }


async def test_a_letter_with_a_row_past_its_date_gets_none(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    # Kela post, sent 1.6.2026 -> due Mon 6.7.2026, before today (29.9.2026): the second row's
    # later date (22.10.) would be late for the letter.
    await _run(
        services,
        user_id,
        "review_document",
        _answers(seeded, _decision(first, sent_date="2026-06-01"), _decision(second)),
    )

    assert await read_deadlines(services, user_id) == []
    assert _cards(await read_findings(services, user_id)) == []


async def test_on_a_tie_the_row_in_force_last_is_the_source(services: CommandServices) -> None:
    user_id = await register(services)
    # The open-ended October row first: it has the smaller id but starts later.
    payload = {**KELA_PAYLOAD, "periods": KELA_PAYLOAD["periods"][::-1]}
    seeded = await seed_review(services, user_id, KELA, payload)
    october, august = seeded.decisions
    assert october.id < august.id
    assert october.period is not None and august.period is not None
    assert october.period.start > august.period.start

    await _run(services, user_id, "review_document", _answers(seeded))

    (deadline,) = await read_deadlines(services, user_id)
    assert deadline.source_decision_id == october.id


async def test_on_a_tie_a_row_with_a_period_is_the_source(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    # The user clears the later row's period: the row that keeps one is in force last.
    await _run(
        services,
        user_id,
        "review_document",
        _answers(seeded, _decision(first), _decision(second, period=None)),
    )

    (deadline,) = await read_deadlines(services, user_id)
    assert deadline.source_decision_id == first.id


async def test_a_dismissed_decision_gets_no_deadline(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    await _run(
        services,
        user_id,
        "review_document",
        _answers(seeded, _decision(first, "dismiss"), _decision(second, "dismiss")),
    )

    assert await read_deadlines(services, user_id) == []
    assert _cards(await read_findings(services, user_id)) == []


async def test_a_dismissed_row_is_not_on_its_letters_card(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    await _run(
        services,
        user_id,
        "review_document",
        _answers(seeded, _decision(first), _decision(second, "dismiss")),
    )

    (deadline,) = await read_deadlines(services, user_id)
    assert deadline.source_decision_id == first.id
    (card,) = _cards(await read_findings(services, user_id))
    assert set(card.related_objects) == {
        _ref(ObjectType.DEADLINE, deadline.id),
        _ref(ObjectType.DECISION, first.id),
    }


async def test_a_replay_creates_nothing_new(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    key = new_id()

    first = await _run(services, user_id, "review_document", _answers(seeded), key)
    after = (await read_deadlines(services, user_id), await read_findings(services, user_id))
    second = await _run(services, user_id, "review_document", _answers(seeded), key)

    assert second.replayed and second.objects == first.objects
    assert (await read_deadlines(services, user_id), await read_findings(services, user_id)) == (
        after
    )
    assert len(after[0]) == 1


@pytest.mark.parametrize(
    ("fields", "corrections", "reason"),
    [
        # Kela post, sent 1.6.2026 -> due Mon 6.7.2026, before today (29.9.2026).
        ({"decision_date": "2026-06-01", "sent_date": "2026-06-01"}, {}, "past_due"),
        # The user clears the letter's appeal instructions in the review.
        ({}, {"appeal": None}, "no_appeal_instructions"),
    ],
)
async def test_a_decision_without_a_deadline_to_propose_gets_none(
    services: CommandServices, fields: dict[str, Any], corrections: dict[str, Any], reason: str
) -> None:
    user_id = await register(services)
    payload = {**KELA_PAYLOAD, "periods": _ONE_ROW, **fields}
    seeded = await seed_review(services, user_id, KELA, payload)
    (decision,) = seeded.decisions

    with structlog.testing.capture_logs() as logs:
        answer = _decision(decision, **corrections)
        await _run(services, user_id, "review_document", _answers(seeded, answer))

    assert await read_deadlines(services, user_id) == []
    assert _cards(await read_findings(services, user_id)) == []
    # The reason only, as a code: no dates, no ids.
    (logged,) = [log for log in logs if log["event"] == "deadline_not_proposed"]
    assert logged == {"event": "deadline_not_proposed", "log_level": "info", "reason": reason}
    (stored,) = await read_decisions(services, user_id)
    assert stored.status is DecisionStatus.ACTIVE


async def test_an_older_letter_superseded_at_once_still_gets_its_deadline(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await seed_decision(
        services,
        user_id,
        decision_date=date(2026, 9, 28),
        period=DatePeriod(start=date(2026, 9, 1)),
        amount=Money(cents=30_000),
    )
    seeded = await seed_review(services, user_id, KELA, {**KELA_PAYLOAD, "periods": _ONE_ROW})
    (older,) = seeded.decisions

    await _run(services, user_id, "review_document", _answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    assert stored[older.id].status is DecisionStatus.SUPERSEDED
    # An older decision can still be appealed: Kela post, sent Tue 15.9.2026 -> served Tue 22.9.
    # -> 30 days: Thu 22.10.2026.
    (deadline,) = await read_deadlines(services, user_id)
    assert (deadline.source_decision_id, deadline.due_date) == (older.id, date(2026, 10, 22))


async def test_tracking_the_new_deadline_clears_its_card(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    await _run(services, user_id, "review_document", _answers(seeded))
    (proposed,) = await read_deadlines(services, user_id)

    tracked = await _run(services, user_id, "track_deadline", {"deadline_id": str(proposed.id)})

    (deadline,) = await read_deadlines(services, user_id)
    (card,) = _cards(await read_findings(services, user_id))
    assert deadline.status is DeadlineStatus.TRACKED
    assert card.status is FindingStatus.ACCEPTED
    assert ResultRef(type=ObjectType.FINDING, id=card.id, status="accepted") in tracked.objects
