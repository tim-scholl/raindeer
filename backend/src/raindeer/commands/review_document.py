"""review_document: the user answers everything read from one document (user only, ADR-0016).

One answer per proposed value, all in one transaction: each proposed fact is confirmed,
corrected or dismissed; each value the extraction couldn't propose (`intake.facts`, missing
values) is given or skipped; each proposed decision (one per period row) is confirmed, with
named field corrections, or dismissed. A review that leaves anything unanswered is refused.

A confirmed decision supersedes the active decisions it revises: same benefit, overlapping
periods, decided no later. When an active one was decided later, the confirmed one is
superseded at once instead. Decisions about `other` benefits, or without a period, supersede
nothing (owner review, task 3.12).

Each confirmed letter gets its appeal deadline proposed, with a `deadline_found` card
(ADR-0018, task 4.5).
"""

from collections.abc import Sequence
from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._crosscheck import is_income_key, request_crosscheck
from raindeer.commands._deadlines import propose_for_decisions
from raindeer.commands._facts import (
    confirm,
    correct,
    dismiss,
    fact_ref,
    new_user_fact,
    request_recomputation,
    supersede_open,
)
from raindeer.commands._findings import add_system_finding, finding_ref, resolve_finding
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import (
    DecisionRepository,
    DocumentRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
    NotFoundError,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.extraction.common import IndexedFieldPath
from raindeer.domain.fact_keys import FactValueError, fact_key, fact_month, validate_fact_value
from raindeer.domain.findings import FindingKind, NewDecisionPayload, Severity
from raindeer.domain.kinds import (
    Authority,
    BenefitCode,
    DecisionField,
    DeliveryMethod,
)
from raindeer.domain.lifecycles import DECISION_LIFECYCLE, DOCUMENT_LIFECYCLE
from raindeer.domain.models import (
    REQUIRED_IN_FORCE,
    AppealInstructions,
    Decision,
    Document,
    Fact,
)
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DecisionStatus, DocumentStatus, FactStatus, FindingStatus
from raindeer.domain.values import DatePeriod, FactValue, Money
from raindeer.intake.catalog import document_specs
from raindeer.intake.facts import MissingFact, month_bounds, plan_stored

_NAME = "review_document"


class FactAction(StrEnum):
    CONFIRM = "confirm"
    CORRECT = "correct"
    DISMISS = "dismiss"


class FactAnswer(CommandInput):
    fact_id: UUID
    action: FactAction
    # The user's value; exactly when correcting.
    value: FactValue | None = None

    @model_validator(mode="after")
    def _value_with_correction(self) -> Self:
        if (self.action is FactAction.CORRECT) != (self.value is not None):
            raise ValueError("a value goes with correct, and only there")
        return self


class MissingAnswer(CommandInput):
    """A value the review asks for, named by its fact key and the field it would come from."""

    key: Annotated[str, Field(max_length=64)]
    field: IndexedFieldPath
    # None: the user skips it (doesn't know, or the document doesn't say). No fact is created.
    value: FactValue | None
    # Only when the document's validity is unknown: for a monthly key any day of the month.
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def _validity(self) -> Self:
        if self.value is None and (self.valid_from or self.valid_to):
            raise ValueError("a skipped value has no validity")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to is before valid_from")
        return self


class DecisionAction(StrEnum):
    CONFIRM = "confirm"
    DISMISS = "dismiss"


# One model per correctable field, so a correction to null is told apart from no correction.
# authority, benefit and decision_date can't be cleared: a decision in force needs them.
class _Correction(CommandInput):
    pass


class AuthorityCorrection(_Correction):
    field: Literal[DecisionField.AUTHORITY]
    value: Authority


class BenefitCorrection(_Correction):
    field: Literal[DecisionField.BENEFIT]
    value: BenefitCode


class DecisionDateCorrection(_Correction):
    field: Literal[DecisionField.DECISION_DATE]
    value: date


class SentDateCorrection(_Correction):
    field: Literal[DecisionField.SENT_DATE]
    value: date | None


class DeliveryMethodCorrection(_Correction):
    field: Literal[DecisionField.DELIVERY_METHOD]
    value: DeliveryMethod | None


class PeriodCorrection(_Correction):
    field: Literal[DecisionField.PERIOD]
    value: DatePeriod | None


class AmountCorrection(_Correction):
    field: Literal[DecisionField.AMOUNT]
    value: Money | None


class IncomeBasisCorrection(_Correction):
    field: Literal[DecisionField.INCOME_BASIS_MONTHLY]
    value: Money | None


class LegalBasisCorrection(_Correction):
    field: Literal[DecisionField.LEGAL_BASIS]
    value: tuple[str, ...]


class AppealCorrection(_Correction):
    field: Literal[DecisionField.APPEAL]
    value: AppealInstructions | None


DecisionCorrection = Annotated[
    AuthorityCorrection
    | BenefitCorrection
    | DecisionDateCorrection
    | SentDateCorrection
    | DeliveryMethodCorrection
    | PeriodCorrection
    | AmountCorrection
    | IncomeBasisCorrection
    | LegalBasisCorrection
    | AppealCorrection,
    Field(discriminator="field"),
]


class DecisionAnswer(CommandInput):
    decision_id: UUID
    action: DecisionAction
    corrections: tuple[DecisionCorrection, ...] = ()

    @model_validator(mode="after")
    def _corrections(self) -> Self:
        if self.action is DecisionAction.DISMISS and self.corrections:
            raise ValueError("a dismissed decision takes no corrections")
        fields = [c.field for c in self.corrections]
        if len(set(fields)) != len(fields):
            raise ValueError("a field is corrected more than once")
        return self


class ReviewDocument(CommandInput):
    document_id: UUID
    facts: tuple[FactAnswer, ...] = ()
    missing: tuple[MissingAnswer, ...] = ()
    decisions: tuple[DecisionAnswer, ...] = ()

    @model_validator(mode="after")
    def _one_answer_each(self) -> Self:
        if len({a.fact_id for a in self.facts}) != len(self.facts):
            raise ValueError("a fact is answered more than once")
        if len({(a.key, a.field) for a in self.missing}) != len(self.missing):
            raise ValueError("a missing value is answered more than once")
        if len({a.decision_id for a in self.decisions}) != len(self.decisions):
            raise ValueError("a decision is answered more than once")
        return self


@command(_NAME, input=ReviewDocument, actors={ActorKind.USER})
async def review_document(ctx: CommandContext, input: ReviewDocument) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    documents = DocumentRepository(ctx.session, ctx.cipher)
    document = await documents.get_for_update(input.document_id)
    if document is None:
        raise NotFoundError(f"no document {input.document_id} for this user")
    # Before anything else: only an extracted document is waiting for its review.
    reviewed = DOCUMENT_LIFECYCLE.transition(document.status, DocumentStatus.REVIEWED)
    facts = await FactRepository(ctx.session, ctx.cipher).list_proposed_from_document_for_update(
        document.id
    )
    decisions = await DecisionRepository(
        ctx.session, ctx.cipher
    ).list_proposed_for_document_for_update(document.id)
    slots = await _missing_slots(ctx, document)
    _check(input, facts, decisions, slots)

    refs: list[ResultRef] = []
    answers = {a.fact_id: a for a in input.facts}
    for fact in facts:
        refs += await _answer_fact(ctx, fact, answers[fact.id])
    for answer in input.missing:
        refs += await _answer_missing(ctx, slots[(answer.key, answer.field)], answer)
    decision_answers = {a.decision_id: a for a in input.decisions}
    confirmed: list[Decision] = []
    for decision in decisions:
        answered = await _answer_decision(ctx, decision, decision_answers[decision.id])
        if answered.status is DecisionStatus.ACTIVE:
            confirmed.append(answered)
        else:
            refs.append(_decision_ref(answered))
    refs += await _settle_revisions(ctx, confirmed)
    # Also for a row superseded at once: an older decision can still be appealed (ADR-0018).
    refs += await propose_for_decisions(ctx, confirmed)

    refs += await _accept_review_findings(ctx, document)
    done = document.evolve(status=reviewed, updated_at=touched_at(ctx, document))
    await documents.update(done)
    refs.append(ResultRef(type=ObjectType.DOCUMENT, id=done.id, status=done.status.value))
    # Confirmed facts and decisions both change what the rules read.
    request_recomputation(ctx)
    income = [f.key for f in facts] + [a.key for a in input.missing]
    if confirmed or any(is_income_key(key) for key in income):
        request_crosscheck(ctx)
    return refs


async def _missing_slots(
    ctx: CommandContext, document: Document
) -> dict[tuple[str, str], MissingFact]:
    extraction = await ExtractionRepository(ctx.session, ctx.cipher).latest_for_document(
        document.id
    )
    if extraction is None:
        return {}
    plan = plan_stored(extraction, document_specs())
    return {(slot.key, slot.field): slot for slot in plan.missing}


def _check(
    input: ReviewDocument,
    facts: list[Fact],
    decisions: list[Decision],
    slots: dict[tuple[str, str], MissingFact],
) -> None:
    """Refuse the review unless it answers exactly what the document proposed, with values
    that fit. Errors name locations and reasons, never values."""
    errors = [
        *_fact_errors(input.facts, facts),
        *_missing_errors(input.missing, slots),
        *_decision_errors(input.decisions, decisions),
    ]
    if not errors:
        errors = _month_errors(input, facts, slots)
    if errors:
        raise InvalidInputError(_NAME, errors)


def _fact_errors(answers: Sequence[FactAnswer], facts: list[Fact]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    by_id = {fact.id: fact for fact in facts}
    for index, answer in enumerate(answers):
        fact = by_id.get(answer.fact_id)
        if fact is None:
            errors.append(_error("not_in_review", "facts", index))
        elif answer.value is not None and not _fits(fact.key, answer.value):
            errors.append(_error("value_error", "facts", index, "value"))
    if by_id.keys() - {a.fact_id for a in answers}:
        errors.append(_error("unanswered", "facts"))
    return errors


def _missing_errors(
    answers: Sequence[MissingAnswer], slots: dict[tuple[str, str], MissingFact]
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for index, answer in enumerate(answers):
        slot = slots.get((answer.key, answer.field))
        if slot is None:
            errors.append(_error("not_in_review", "missing", index))
            continue
        if answer.value is None:
            continue
        if not _fits(slot.key, answer.value):
            errors.append(_error("value_error", "missing", index, "value"))
        errors += _validity_errors(slot, answer, index)
    if slots.keys() - {(a.key, a.field) for a in answers}:
        errors.append(_error("unanswered", "missing"))
    return errors


def _decision_errors(
    answers: Sequence[DecisionAnswer], decisions: list[Decision]
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    proposed = {decision.id: decision for decision in decisions}
    for index, answer in enumerate(answers):
        decision = proposed.get(answer.decision_id)
        if decision is None:
            errors.append(_error("not_in_review", "decisions", index))
        elif answer.action is DecisionAction.CONFIRM:
            corrected = _corrected(decision, answer)
            if any(corrected[name] is None for name in REQUIRED_IN_FORCE):
                errors.append(_error("required_field_missing", "decisions", index, "corrections"))
    if proposed.keys() - {a.decision_id for a in answers}:
        errors.append(_error("unanswered", "decisions"))
    return errors


def _month_errors(
    input: ReviewDocument, facts: list[Fact], slots: dict[tuple[str, str], MissingFact]
) -> list[dict[str, Any]]:
    """An undated value's answer is its month's total, so it can't share a key and month with
    another value this review keeps: one would silently replace the other. The user adds the
    entry to that month's value instead and skips it here (owner review, task 3.12)."""
    taken: dict[tuple[str, date], int] = {}
    answers = {a.fact_id: a for a in input.facts}
    for fact in facts:
        month = fact_month(fact.key, fact.valid_from)
        if month is not None and answers[fact.id].action is not FactAction.DISMISS:
            taken[(fact.key, month)] = taken.get((fact.key, month), 0) + 1
    undated: list[tuple[int, tuple[str, date]]] = []
    for index, answer in enumerate(input.missing):
        slot = slots[(answer.key, answer.field)]
        if answer.value is None or not fact_key(slot.key).periodic:
            continue
        day = slot.valid_from if slot.validity_known else answer.valid_from
        assert day is not None  # a known month, or checked in _validity_errors
        key_month = (slot.key, day.replace(day=1))
        taken[key_month] = taken.get(key_month, 0) + 1
        if not slot.validity_known:
            undated.append((index, key_month))
    return [
        _error("month_taken", "missing", index, "valid_from")
        for index, key_month in undated
        if taken[key_month] > 1
    ]


def _validity_errors(slot: MissingFact, answer: MissingAnswer, index: int) -> list[dict[str, Any]]:
    """A document's validity stands; an unknown one the user gives (a month for monthly keys)."""
    if slot.validity_known:
        given = [name for name in ("valid_from", "valid_to") if getattr(answer, name)]
        return [_error("unexpected_validity", "missing", index, name) for name in given[:1]]
    if answer.valid_from is None:
        return [_error("validity_required", "missing", index, "valid_from")]
    if fact_key(slot.key).periodic and answer.valid_to is not None:
        # The month is the validity: it runs from its first day to its last.
        return [_error("unexpected_validity", "missing", index, "valid_to")]
    return []


def _fits(key: str, value: FactValue) -> bool:
    try:
        validate_fact_value(key, value)
    except FactValueError:
        return False
    return True


def _error(type: str, *loc: str | int) -> dict[str, Any]:
    return {"loc": list(loc), "type": type}


async def _answer_fact(ctx: CommandContext, fact: Fact, answer: FactAnswer) -> list[ResultRef]:
    if answer.action is FactAction.CONFIRM:
        return await confirm(ctx, fact)
    if answer.action is FactAction.DISMISS:
        return await dismiss(ctx, fact)
    assert answer.value is not None  # FactAnswer's validator
    return await correct(ctx, fact, answer.value)


async def _answer_missing(
    ctx: CommandContext, slot: MissingFact, answer: MissingAnswer
) -> list[ResultRef]:
    if answer.value is None:
        return []
    valid_from, valid_to = slot.valid_from, slot.valid_to
    if not slot.validity_known:
        valid_from, valid_to = answer.valid_from, answer.valid_to
    periodic = fact_key(slot.key).periodic
    if periodic:
        assert valid_from is not None  # checked in _validity_errors
        valid_from, valid_to = month_bounds(valid_from)
    month = fact_month(slot.key, valid_from)
    replaced, refs = await supersede_open(ctx, slot.key, month=month, proposals=False)
    fact = new_user_fact(
        ctx,
        slot.key,
        answer.value,
        FactStatus.CONFIRMED,
        valid_from=valid_from,
        valid_to=valid_to,
        supersedes_id=replaced,
    )
    await FactRepository(ctx.session, ctx.cipher).add(fact)
    return [*refs, fact_ref(fact)]


def _corrected(decision: Decision, answer: DecisionAnswer) -> dict[str, Any]:
    """The decision's correctable fields with the answer's corrections applied."""
    values = {field.value: getattr(decision, field.value) for field in DecisionField}
    for correction in answer.corrections:
        values[correction.field.value] = correction.value
    return values


async def _answer_decision(
    ctx: CommandContext, decision: Decision, answer: DecisionAnswer
) -> Decision:
    """The decision dismissed, or confirmed active with the answer's corrections."""
    if answer.action is DecisionAction.DISMISS:
        status = DECISION_LIFECYCLE.transition(decision.status, DecisionStatus.DISMISSED)
        answered = decision.evolve(status=status, updated_at=touched_at(ctx, decision))
    else:
        # A correction to the value already read changes nothing: its source stays the document.
        changed = tuple(
            c.field for c in answer.corrections if getattr(decision, c.field.value) != c.value
        )
        answered = decision.evolve(
            **_corrected(decision, answer),
            corrected_fields=changed,
            status=DECISION_LIFECYCLE.transition(decision.status, DecisionStatus.ACTIVE),
            updated_at=touched_at(ctx, decision),
        )
    await DecisionRepository(ctx.session, ctx.cipher).update(answered)
    return answered


async def _settle_revisions(ctx: CommandContext, confirmed: list[Decision]) -> list[ResultRef]:
    """Settle which of the document's confirmed rows and the active decisions they overlap
    stay in force, and add one `new_decision` finding for the document's revision."""
    repository = DecisionRepository(ctx.session, ctx.cipher)
    actives = await repository.list_active_for_update()
    refs: list[ResultRef] = []
    revising: list[Decision] = []
    revised: dict[UUID, Decision] = {}
    for row in confirmed:
        overlapping = [active for active in actives if _revises(row, active)]
        assert row.decision_date is not None  # the domain requires it once active
        if any(a.decision_date and a.decision_date > row.decision_date for a in overlapping):
            # An older letter reviewed after a newer one: the newer stays in force.
            superseded = row.evolve(
                status=DECISION_LIFECYCLE.transition(row.status, DecisionStatus.SUPERSEDED)
            )
            await repository.update(superseded)
            refs.append(_decision_ref(superseded))
            continue
        refs.append(_decision_ref(row))
        if overlapping:
            revising.append(row)
            revised.update((active.id, active) for active in overlapping)
    for active in revised.values():
        ended = active.evolve(
            status=DECISION_LIFECYCLE.transition(active.status, DecisionStatus.SUPERSEDED),
            updated_at=touched_at(ctx, active),
        )
        await repository.update(ended)
        refs.append(_decision_ref(ended))
    if not revised:
        return refs
    # Both amounts are the ones in force last: the latest-starting row on each side.
    latest = max(revising, key=_start)
    previous = max(revised.values(), key=_start)
    assert latest.benefit is not None
    payload = NewDecisionPayload(
        decision=_ref(latest),
        benefit_code=latest.benefit,
        amount_monthly=latest.amount,
        previous_amount_monthly=previous.amount,
    )
    related = [*(_ref(d) for d in revising), *(_ref(d) for d in revised.values())]
    # Attention: a revised decision changes what is paid (for owner review, task 3.12).
    finding = await add_system_finding(ctx, payload, Severity.ATTENTION, related)
    if finding is not None:
        refs.append(finding_ref(finding))
    return refs


def _start(decision: Decision) -> tuple[date, UUID]:
    return (decision.period.start if decision.period else date.min, decision.id)


def _revises(confirmed: Decision, active: Decision) -> bool:
    if active.id == confirmed.id or active.document_id == confirmed.document_id:
        # Rows of one document cover different periods of one decision.
        return False
    if confirmed.benefit in (None, BenefitCode.OTHER) or active.benefit != confirmed.benefit:
        return False
    if confirmed.period is None or active.period is None:
        return False
    return _overlap(confirmed.period, active.period)


def _overlap(a: DatePeriod, b: DatePeriod) -> bool:
    a_end = a.end or date.max
    b_end = b.end or date.max
    return a.start <= b_end and b.start <= a_end


async def _accept_review_findings(ctx: CommandContext, document: Document) -> list[ResultRef]:
    """The document's `document_review` finding leaves the inbox: the review is done."""
    about = ObjectRef(type=ObjectType.DOCUMENT, id=document.id)
    findings = FindingRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for finding in await findings.list_new_about_for_update(about):
        if finding.kind is FindingKind.DOCUMENT_REVIEW:
            accepted = await resolve_finding(ctx, finding, FindingStatus.ACCEPTED)
            refs.append(finding_ref(accepted))
    return refs


def _ref(decision: Decision) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=decision.id)


def _decision_ref(decision: Decision) -> ResultRef:
    return ResultRef(type=ObjectType.DECISION, id=decision.id, status=decision.status.value)
