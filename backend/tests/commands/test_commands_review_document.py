"""review_document: the user answers everything read from one document at once (ADR-0016).

Documents are built through repositories as `record_extraction` (task 3.11) will leave them
(`command_support.seed_review`). Values are TEST values.
"""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    KELA_PAYLOAD,
    NOW,
    REGISTER_PAYLOAD,
    SeededReview,
    read_decisions,
    read_documents,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_decision,
    seed_finding,
    seed_review,
    set_document_status,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import FindingKind, NewDecisionPayload, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    DecisionField,
    DocumentType,
)
from raindeer.domain.models import AppealInstructions, Decision, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DecisionStatus,
    DocumentStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.domain.values import DatePeriod, Money, MoneyValue

EARNED = "income.earned_monthly_gross"
OTHER = "income.other_monthly"
KELA = DocumentType.KELA_DECISION
PAYSLIP = DocumentType.PAYSLIP
LATER = NOW + timedelta(minutes=5)

PAYSLIP_PAYLOAD: dict[str, Any] = {
    "employer": "TEST Oy",
    "pay_period": {"start": "2026-08-01", "end": "2026-08-31"},
    "payment_date": None,
    "gross": {"cents": 120_000},
    "deductions": [{"kind": "withholding_tax", "amount": {"cents": 12_000}}],
    "net": {"cents": 108_000},
}


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents}}


def _confirm(fact: Fact) -> dict[str, Any]:
    return {"fact_id": str(fact.id), "action": "confirm"}


def _decision(decision: Decision, action: str = "confirm", **corrections: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {"decision_id": str(decision.id), "action": action}
    if corrections:
        answer["corrections"] = [{"field": f, "value": v} for f, v in corrections.items()]
    return answer


def _register_answers(seeded: SeededReview) -> dict[str, Any]:
    """A complete review of the register seed: three proposed facts, one missing value."""
    july, august, september = seeded.facts
    return {
        "document_id": str(seeded.document.id),
        "facts": [
            _confirm(july),
            {"fact_id": str(august.id), "action": "correct", "value": _money(36_000)},
            {"fact_id": str(september.id), "action": "dismiss"},
        ],
        "missing": [{"key": EARNED, "field": "entries[2].gross", "value": _money(61_000)}],
    }


def _kela_answers(seeded: SeededReview, *decisions: dict[str, Any]) -> dict[str, Any]:
    answers = decisions or tuple(_decision(d) for d in seeded.decisions)
    return {"document_id": str(seeded.document.id), "decisions": list(answers)}


async def _review(
    services: CommandServices,
    user_id: UUID,
    input: dict[str, Any],
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        "review_document",
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


async def _snapshot(services: CommandServices, user_id: UUID) -> tuple[Any, ...]:
    return (
        await read_facts(services, user_id),
        await read_decisions(services, user_id),
        await read_documents(services, user_id),
        await read_findings(services, user_id),
        await _commands(services, user_id),
    )


async def _refused(
    services: CommandServices, user_id: UUID, input: dict[str, Any]
) -> InvalidInputError:
    before = await _snapshot(services, user_id)
    with pytest.raises(InvalidInputError) as refused:
        await _review(services, user_id, input)
    assert await _snapshot(services, user_id) == before
    return refused.value


def _types(error: InvalidInputError) -> list[tuple[Any, ...]]:
    return [(*e["loc"], e["type"]) for e in error.errors]


# --- Facts and missing values ----------------------------------------------------------------


async def test_a_full_review_of_facts(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    july, august, september = seeded.facts
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _review(services, user_id, _register_answers(seeded))

    facts = {fact.id: fact for fact in await read_facts(services, user_id)}
    assert facts[july.id].status is FactStatus.CONFIRMED
    assert facts[august.id].status is FactStatus.SUPERSEDED
    assert facts[september.id].status is FactStatus.DISMISSED
    new = [f for f in facts.values() if f.id not in {july.id, august.id, september.id}]
    corrected, supplied = sorted(new, key=lambda f: f.key != OTHER)
    assert (corrected.key, corrected.value, corrected.supersedes_id) == (
        OTHER,
        MoneyValue(value=Money(cents=36_000)),
        august.id,
    )
    # The value the review asked for, for the month the document gave.
    assert (supplied.key, supplied.value, supplied.valid_from, supplied.valid_to) == (
        EARNED,
        MoneyValue(value=Money(cents=61_000)),
        date(2026, 8, 1),
        date(2026, 8, 31),
    )
    for fact in (corrected, supplied):
        assert (fact.status, fact.source_type) == (FactStatus.CONFIRMED, ProvenanceKind.USER)
    (document,) = await read_documents(services, user_id)
    assert (document.status, document.updated_at) == (DocumentStatus.REVIEWED, LATER)
    (finding,) = await read_findings(services, user_id)
    assert (finding.id, finding.status) == (seeded.finding.id, FindingStatus.ACCEPTED)
    listed = {(ref.type, ref.id) for ref in result.objects}
    assert {
        (ObjectType.DOCUMENT, document.id),
        (ObjectType.FINDING, finding.id),
        *((ObjectType.FACT, fact_id) for fact_id in facts),
    } <= listed
    assert recomputations == [user_id]


async def test_a_partial_review_is_refused_with_nothing_written(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)

    without_fact = {**complete, "facts": complete["facts"][1:]}
    without_missing = {**complete, "missing": []}

    error = await _refused(services, user_id, without_fact)
    assert _types(error) == [("facts", "unanswered")]
    error = await _refused(services, user_id, without_missing)
    assert _types(error) == [("missing", "unanswered")]


async def test_answers_outside_the_review_are_refused(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    stranger = {"fact_id": str(new_id()), "action": "confirm"}
    unknown_slot = {"key": OTHER, "field": "entries[2].gross", "value": _money(1)}
    stray_decision = {"decision_id": str(new_id()), "action": "dismiss"}

    error = await _refused(services, user_id, {**complete, "facts": [*complete["facts"], stranger]})
    assert _types(error) == [("facts", 3, "not_in_review")]
    error = await _refused(
        services, user_id, {**complete, "missing": [*complete["missing"], unknown_slot]}
    )
    assert _types(error) == [("missing", 1, "not_in_review")]
    error = await _refused(services, user_id, {**complete, "decisions": [stray_decision]})
    assert _types(error) == [("decisions", 0, "not_in_review")]


async def test_an_answer_given_twice_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)

    with pytest.raises(InvalidInputError):
        await _review(
            services, user_id, {**complete, "facts": [*complete["facts"], complete["facts"][0]]}
        )
    with pytest.raises(InvalidInputError):
        await _review(
            services,
            user_id,
            {**complete, "missing": [*complete["missing"], complete["missing"][0]]},
        )


async def test_a_correction_must_fit_the_key(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    facts = list(complete["facts"])
    facts[1] = {**facts[1], "value": {"type": "integer", "value": 3}}
    missing = [{**complete["missing"][0], "value": {"type": "code", "value": "wages"}}]

    error = await _refused(services, user_id, {**complete, "facts": facts})
    assert _types(error) == [("facts", 1, "value", "value_error")]
    error = await _refused(services, user_id, {**complete, "missing": missing})
    assert _types(error) == [("missing", 0, "value", "value_error")]


@pytest.mark.parametrize(
    "answer",
    [
        {"fact_id": "X", "action": "correct"},
        {"fact_id": "X", "action": "confirm", "value": {"type": "money", "value": {"cents": 1}}},
        {"fact_id": "X", "action": "keep"},
    ],
)
async def test_a_fact_answer_carries_a_value_exactly_when_it_corrects(
    services: CommandServices, answer: dict[str, Any]
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    facts = [{**answer, "fact_id": str(seeded.facts[0].id)}, *complete["facts"][1:]]

    with pytest.raises(InvalidInputError):
        await _review(services, user_id, {**complete, "facts": facts})


async def test_a_skipped_missing_value_creates_no_fact(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    skipped = [{**complete["missing"][0], "value": None}]

    await _review(services, user_id, {**complete, "missing": skipped})

    seeded_ids = {fact.id for fact in seeded.facts}
    new = [f for f in await read_facts(services, user_id) if f.id not in seeded_ids]
    # Only the correction's new fact; nothing for the skipped value.
    assert [f.key for f in new] == [OTHER]


async def test_an_undated_value_needs_its_month(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(
        services, user_id, PAYSLIP, PAYSLIP_PAYLOAD, (("payment_date", "not_in_text"),)
    )
    assert seeded.facts == []
    answer = {"key": EARNED, "field": "gross", "value": _money(120_000)}
    input = {"document_id": str(seeded.document.id), "missing": [answer]}

    error = await _refused(services, user_id, input)
    assert _types(error) == [("missing", 0, "valid_from", "validity_required")]
    error = await _refused(
        services,
        user_id,
        {**input, "missing": [{**answer, "valid_from": "2026-09-15", "valid_to": "2026-09-20"}]},
    )
    assert _types(error) == [("missing", 0, "valid_to", "unexpected_validity")]

    await _review(services, user_id, {**input, "missing": [{**answer, "valid_from": "2026-09-15"}]})

    (fact,) = await read_facts(services, user_id)
    assert (fact.key, fact.valid_from, fact.valid_to) == (
        EARNED,
        date(2026, 9, 1),
        date(2026, 9, 30),
    )


async def test_a_dated_value_takes_the_documents_validity(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    dated = [{**complete["missing"][0], "valid_from": "2026-09-01"}]

    error = await _refused(services, user_id, {**complete, "missing": dated})
    assert _types(error) == [("missing", 0, "valid_from", "unexpected_validity")]


async def test_a_skip_gives_no_validity(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    complete = _register_answers(seeded)
    skipped = [{**complete["missing"][0], "value": None, "valid_from": "2026-09-01"}]

    with pytest.raises(InvalidInputError):
        await _review(services, user_id, {**complete, "missing": skipped})


async def test_facts_resolved_before_the_review_need_no_answer(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    july = seeded.facts[0]
    await dispatch(
        services,
        "confirm_fact",
        {"fact_id": str(july.id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    complete = _register_answers(seeded)

    await _review(services, user_id, {**complete, "facts": complete["facts"][1:]})

    (document,) = await read_documents(services, user_id)
    assert document.status is DocumentStatus.REVIEWED


# --- Decisions ----------------------------------------------------------------------------------


async def test_a_two_period_decision_is_confirmed_row_by_row(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions
    services.clock.value = LATER  # type: ignore[attr-defined]

    await _review(services, user_id, _kela_answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    for decision in (first, second):
        assert stored[decision.id].status is DecisionStatus.ACTIVE
        assert stored[decision.id].corrected_fields == ()
        assert stored[decision.id].updated_at == LATER
    # No earlier decision to revise: no new_decision finding (the letter's deadline card: task
    # 4.5).
    findings = await read_findings(services, user_id)
    assert {f.kind for f in findings} == {FindingKind.DOCUMENT_REVIEW, FindingKind.DEADLINE_FOUND}
    (finding,) = [f for f in findings if f.kind is FindingKind.DOCUMENT_REVIEW]
    assert finding.status is FindingStatus.ACCEPTED


async def test_a_corrected_decision_field_is_the_users(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions
    appeal = {"type": "appeal", "recipient": "TEST lautakunta", "period_days": 30}

    await _review(
        services,
        user_id,
        _kela_answers(
            seeded,
            _decision(
                first,
                amount={"cents": 41_330},
                # The same value as read: not a correction.
                decision_date="2026-09-14",
                appeal=appeal,
                sent_date=None,
            ),
            _decision(second, "dismiss"),
        ),
    )

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    confirmed = stored[first.id]
    assert confirmed.status is DecisionStatus.ACTIVE
    assert confirmed.amount == Money(cents=41_330)
    assert confirmed.appeal == AppealInstructions(
        type=AppealType.APPEAL, recipient="TEST lautakunta", period_days=30
    )
    assert confirmed.sent_date is None
    assert set(confirmed.corrected_fields) == {
        DecisionField.AMOUNT,
        DecisionField.APPEAL,
        DecisionField.SENT_DATE,
    }
    assert stored[second.id].status is DecisionStatus.DISMISSED


async def test_every_decision_must_be_answered(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, _ = seeded.decisions

    error = await _refused(services, user_id, _kela_answers(seeded, _decision(first)))
    assert _types(error) == [("decisions", "unanswered")]


@pytest.mark.parametrize(
    "corrections",
    [
        [{"field": "amount", "value": {"cents": 1}}, {"field": "amount", "value": {"cents": 2}}],
        [{"field": "decision_date", "value": None}],
        [{"field": "status", "value": "active"}],
    ],
)
async def test_corrections_are_named_once_and_required_fields_never_cleared(
    services: CommandServices, corrections: list[dict[str, Any]]
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions
    answer = {**_decision(first), "corrections": corrections}

    with pytest.raises(InvalidInputError):
        await _review(services, user_id, _kela_answers(seeded, answer, _decision(second)))


async def test_a_dismissal_carries_no_corrections(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    with pytest.raises(InvalidInputError):
        await _review(
            services,
            user_id,
            _kela_answers(
                seeded, _decision(first, "dismiss", amount={"cents": 1}), _decision(second)
            ),
        )


@pytest.mark.parametrize("field", ["authority", "benefit", "decision_date"])
async def test_an_incomplete_decision_is_stored_and_confirmed_only_with_the_value(
    services: CommandServices, field: str
) -> None:
    user_id = await register(services)
    payload = {**KELA_PAYLOAD, field: None, "periods": KELA_PAYLOAD["periods"][:1]}
    seeded = await seed_review(services, user_id, KELA, payload, ((field, "not_in_text"),))
    (proposed,) = seeded.decisions
    assert getattr(proposed, field) is None

    error = await _refused(services, user_id, _kela_answers(seeded))
    assert _types(error) == [("decisions", 0, "corrections", "required_field_missing")]
    # Dismissing it needs no value.
    supplied = {"authority": "kela", "benefit": "housing_allowance", "decision_date": "2026-09-14"}

    await _review(
        services, user_id, _kela_answers(seeded, _decision(proposed, **{field: supplied[field]}))
    )

    (stored,) = await read_decisions(services, user_id)
    assert stored.status is DecisionStatus.ACTIVE
    assert stored.corrected_fields == (DecisionField(field),)


async def test_an_incomplete_decision_can_be_dismissed(services: CommandServices) -> None:
    user_id = await register(services)
    payload = {**KELA_PAYLOAD, "benefit": None, "periods": KELA_PAYLOAD["periods"][:1]}
    seeded = await seed_review(services, user_id, KELA, payload, (("benefit", "not_in_text"),))

    await _review(
        services, user_id, _kela_answers(seeded, _decision(seeded.decisions[0], "dismiss"))
    )

    (stored,) = await read_decisions(services, user_id)
    assert stored.status is DecisionStatus.DISMISSED


# --- Revising decisions ------------------------------------------------------------------------


async def test_a_revising_decision_supersedes_the_active_one(services: CommandServices) -> None:
    user_id = await register(services)
    earlier = await seed_decision(
        services,
        user_id,
        period=DatePeriod(start=date(2026, 6, 1)),
        amount=Money(cents=39_000),
    )
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions

    await _review(services, user_id, _kela_answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    assert stored[earlier.id].status is DecisionStatus.SUPERSEDED
    assert stored[first.id].status is DecisionStatus.ACTIVE
    assert stored[second.id].status is DecisionStatus.ACTIVE
    (new_decision,) = [
        f for f in await read_findings(services, user_id) if f.kind is FindingKind.NEW_DECISION
    ]
    # One finding for the document, with the amounts in force last on each side: the new
    # decision's open-ended row from October.
    assert new_decision.payload == NewDecisionPayload(
        decision=ObjectRef(type=ObjectType.DECISION, id=second.id),
        benefit_code=BenefitCode.HOUSING_ALLOWANCE,
        amount_monthly=Money(cents=28_815),
        previous_amount_monthly=Money(cents=39_000),
    )
    assert set(new_decision.related_objects) == {
        ObjectRef(type=ObjectType.DECISION, id=first.id),
        ObjectRef(type=ObjectType.DECISION, id=second.id),
        ObjectRef(type=ObjectType.DECISION, id=earlier.id),
    }
    assert (new_decision.status, new_decision.severity) == (FindingStatus.NEW, Severity.ATTENTION)


async def test_an_open_new_decision_finding_is_not_repeated(services: CommandServices) -> None:
    user_id = await register(services)
    earlier = await seed_decision(
        services, user_id, period=DatePeriod(start=date(2026, 6, 1)), amount=Money(cents=39_000)
    )
    seeded = await seed_review(services, user_id, KELA)
    first, second = seeded.decisions
    related = (
        ObjectRef(type=ObjectType.DECISION, id=earlier.id),
        ObjectRef(type=ObjectType.DECISION, id=second.id),
        ObjectRef(type=ObjectType.DECISION, id=first.id),
    )
    payload = NewDecisionPayload(decision=related[1], benefit_code=BenefitCode.HOUSING_ALLOWANCE)
    existing = await seed_finding(services, user_id, payload, related=related)

    await _review(services, user_id, _kela_answers(seeded))

    open_ones = [
        f for f in await read_findings(services, user_id) if f.kind is FindingKind.NEW_DECISION
    ]
    assert [f.id for f in open_ones] == [existing.id]


@pytest.mark.parametrize(
    "earlier",
    [
        # Another benefit.
        {"benefit": BenefitCode.YLEISTUKI, "period": DatePeriod(start=date(2026, 6, 1))},
        # Ended before the new periods start.
        {"period": DatePeriod(start=date(2026, 1, 1), end=date(2026, 7, 31))},
        # No period to compare.
        {"period": None},
        # Not in force.
        {"period": DatePeriod(start=date(2026, 6, 1)), "status": DecisionStatus.DISMISSED},
    ],
)
async def test_a_decision_supersedes_only_an_overlapping_one_for_its_benefit(
    services: CommandServices, earlier: dict[str, Any]
) -> None:
    user_id = await register(services)
    kept = await seed_decision(services, user_id, **earlier)
    seeded = await seed_review(services, user_id, KELA)

    await _review(services, user_id, _kela_answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    assert stored[kept.id].status is kept.status
    assert not [
        f for f in await read_findings(services, user_id) if f.kind is FindingKind.NEW_DECISION
    ]


async def test_decisions_about_other_benefits_never_supersede(services: CommandServices) -> None:
    user_id = await register(services)
    kept = await seed_decision(
        services, user_id, benefit=BenefitCode.OTHER, period=DatePeriod(start=date(2026, 6, 1))
    )
    payload = {**KELA_PAYLOAD, "benefit": "other"}
    seeded = await seed_review(services, user_id, KELA, payload)

    await _review(services, user_id, _kela_answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    assert stored[kept.id].status is DecisionStatus.ACTIVE


async def test_an_older_letter_reviewed_late_is_superseded_at_once(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    newer = await seed_decision(
        services,
        user_id,
        decision_date=date(2026, 10, 2),
        period=DatePeriod(start=date(2026, 9, 1)),
        amount=Money(cents=30_000),
    )
    payload = {**KELA_PAYLOAD, "periods": KELA_PAYLOAD["periods"][:1]}
    seeded = await seed_review(services, user_id, KELA, payload)
    (older,) = seeded.decisions

    await _review(services, user_id, _kela_answers(seeded))

    stored = {d.id: d for d in await read_decisions(services, user_id)}
    assert stored[newer.id].status is DecisionStatus.ACTIVE
    assert stored[older.id].status is DecisionStatus.SUPERSEDED
    assert not [
        f for f in await read_findings(services, user_id) if f.kind is FindingKind.NEW_DECISION
    ]


# --- Document state, actors -------------------------------------------------------------------


@pytest.mark.parametrize("status", [DocumentStatus.RECEIVED, DocumentStatus.PARSING])
async def test_only_an_extracted_document_is_reviewed(
    services: CommandServices, status: DocumentStatus
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    await set_document_status(services, user_id, seeded.document, status)

    with pytest.raises(TransitionNotAllowedError):
        await _review(services, user_id, _register_answers(seeded))


async def test_a_reviewed_document_is_not_reviewed_again(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    await _review(services, user_id, _register_answers(seeded))

    with pytest.raises(TransitionNotAllowedError):
        await _review(services, user_id, {"document_id": str(seeded.document.id)})


async def test_another_users_document_is_not_found(services: CommandServices) -> None:
    owner = await register(services)
    other = await register(services)
    seeded = await seed_review(services, owner)

    with pytest.raises(ObjectNotFoundError):
        await _review(services, other, _register_answers(seeded))


@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.system("test_job")])
async def test_only_the_user_reviews(services: CommandServices, actor: Actor) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)

    with pytest.raises(ActorNotPermittedError):
        await _review(services, user_id, _register_answers(seeded), actor=actor)
    assert await _commands(services, user_id) == ["register_user"]


async def test_a_replay_changes_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id, KELA)
    key = new_id()

    first = await _review(services, user_id, _kela_answers(seeded), key=key)
    after = await _snapshot(services, user_id)
    second = await _review(services, user_id, _kela_answers(seeded), key=key)

    assert second.replayed and second.objects == first.objects
    assert await _snapshot(services, user_id) == after


async def test_authority_correction_is_typed(services: CommandServices) -> None:
    user_id = await register(services)
    payload = {**KELA_PAYLOAD, "authority": None, "periods": KELA_PAYLOAD["periods"][:1]}
    seeded = await seed_review(services, user_id, KELA, payload, (("authority", "missing"),))

    with pytest.raises(InvalidInputError):
        await _review(
            services,
            user_id,
            _kela_answers(seeded, _decision(seeded.decisions[0], authority="vero")),
        )
    await _review(
        services, user_id, _kela_answers(seeded, _decision(seeded.decisions[0], authority="kela"))
    )
    (stored,) = await read_decisions(services, user_id)
    assert stored.authority is Authority.KELA


# --- Undated values and months ------------------------------------------------------------


def _wages(paid: str | None, cents: int | None) -> dict[str, Any]:
    gross = None if cents is None else {"cents": cents}
    return {
        "payer": "TEST Oy",
        "income_type": "wages",
        "payment_date": paid,
        "earning_period": None,
        "gross": gross,
    }


async def _undated_review(services: CommandServices, user_id: UUID, *entries: Any) -> SeededReview:
    payload = {**REGISTER_PAYLOAD, "entries": list(entries)}
    issues = tuple(
        (f"entries[{i}].payment_date", "missing")
        for i, entry in enumerate(entries)
        if entry["payment_date"] is None
    )
    return await seed_review(services, user_id, payload=payload, issues=issues)


def _undated(index: int, day: str, cents: int = 61_000) -> dict[str, Any]:
    return {
        "key": EARNED,
        "field": f"entries[{index}].gross",
        "value": _money(cents),
        "valid_from": day,
    }


async def test_an_undated_value_may_not_replace_a_month_the_review_keeps(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    seeded = await _undated_review(
        services, user_id, _wages("2026-08-05", 60_000), _wages(None, 61_000)
    )
    (august,) = seeded.facts
    document_id = str(seeded.document.id)

    error = await _refused(
        services,
        user_id,
        {
            "document_id": document_id,
            "facts": [_confirm(august)],
            "missing": [_undated(1, "2026-08-20")],
        },
    )
    assert _types(error) == [("missing", 0, "valid_from", "month_taken")]

    # Dismissing the month's proposal frees the month for the user's total.
    await _review(
        services,
        user_id,
        {
            "document_id": document_id,
            "facts": [{"fact_id": str(august.id), "action": "dismiss"}],
            "missing": [_undated(1, "2026-08-20", 121_000)],
        },
    )
    confirmed = [f for f in await read_facts(services, user_id) if f.status is FactStatus.CONFIRMED]
    assert [(f.value, f.valid_from) for f in confirmed] == [
        (MoneyValue(value=Money(cents=121_000)), date(2026, 8, 1))
    ]


async def test_two_undated_values_may_not_share_a_month(services: CommandServices) -> None:
    user_id = await register(services)
    seeded = await _undated_review(services, user_id, _wages(None, 1_000), _wages(None, 2_000))
    document_id = str(seeded.document.id)

    error = await _refused(
        services,
        user_id,
        {
            "document_id": document_id,
            "missing": [_undated(0, "2026-08-01"), _undated(1, "2026-08-31")],
        },
    )
    assert _types(error) == [
        ("missing", 0, "valid_from", "month_taken"),
        ("missing", 1, "valid_from", "month_taken"),
    ]

    await _review(
        services,
        user_id,
        {
            "document_id": document_id,
            "missing": [_undated(0, "2026-08-01"), _undated(1, "2026-09-01")],
        },
    )
    months = sorted(f.valid_from for f in await read_facts(services, user_id) if f.valid_from)
    assert months == [date(2026, 8, 1), date(2026, 9, 1)]


# --- The review card ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["accept_finding", "dismiss_finding"])
async def test_the_review_card_is_cleared_only_by_the_review(
    services: CommandServices, name: str
) -> None:
    user_id = await register(services)
    seeded = await seed_review(services, user_id)
    before = await _snapshot(services, user_id)

    with pytest.raises(TransitionNotAllowedError):
        await dispatch(
            services,
            name,
            {"finding_id": str(seeded.finding.id)},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert await _snapshot(services, user_id) == before
