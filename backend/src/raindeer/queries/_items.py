"""Items that several views show: facts, timeline entries and events, and decision summaries.

The provenance of each shown value is set here (rules from task 1.9, under owner review in
STATUS.md): a fact's value has the fact's `source_type`; a decision's dates and amounts come
from the `document`; deadlines, obligations' next dates and drafts' reply dates are
`calculated` by the engines. A document's received date is when the app stored it, not a value
read from anything, so it carries no provenance.

View models declare no defaults: OpenAPI then marks every field required, also `kind`.
"""

from collections.abc import Mapping
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from raindeer.commands._framework import HELSINKI
from raindeer.db.repositories import (
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    FactRepository,
    NotificationRepository,
)
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import FACT_KEYS, FactCategory, ProvenanceKind, Unit, fact_key
from raindeer.domain.kinds import (
    Authority,
    BenefitCode,
    DeadlineAssumption,
    DeadlineKind,
    DecisionField,
    DocumentType,
    ObligationKind,
)
from raindeer.domain.models import Deadline, Decision, Document, Draft, Fact, Obligation
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    NotificationStatus,
)
from raindeer.domain.values import FactValue
from raindeer.queries._view import (
    DueDate,
    Sourced,
    UserAction,
    ViewContext,
    ViewModel,
    deadline_actions,
    fact_actions,
)

_FACT_KEY_ORDER = {key: index for index, key in enumerate(FACT_KEYS)}


class FactItem(ViewModel):
    id: UUID
    key: str
    category: FactCategory
    value: FactValue
    unit: Unit | None
    # The key is recorded month by month (one fact per month, ADR-0016); the file shows its facts
    # as one row with their months.
    periodic: bool
    # Proposed facts carry the provenance of their source too, also an agent's proposal
    # (`user`, task 1.6); the UI tells them apart by `status`.
    provenance: ProvenanceKind
    source_id: UUID | None
    valid_from: date | None
    valid_to: date | None
    status: FactStatus
    supersedes_id: UUID | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    actions: list[UserAction]


def fact_item(fact: Fact) -> FactItem:
    spec = fact_key(fact.key)
    return FactItem(
        id=fact.id,
        key=fact.key,
        category=spec.category,
        value=fact.value,
        unit=spec.unit,
        periodic=spec.periodic,
        provenance=fact.source_type,
        source_id=fact.source_id,
        valid_from=fact.valid_from,
        valid_to=fact.valid_to,
        status=fact.status,
        supersedes_id=fact.supersedes_id,
        created_at=fact.created_at,
        updated_at=fact.updated_at,
        actions=fact_actions(fact.status),
    )


async def open_facts(ctx: ViewContext) -> list[Fact]:
    """Proposed and confirmed facts in registry order, then oldest first."""
    repo = ctx.repo(FactRepository)
    facts = [
        *await repo.list(status=FactStatus.PROPOSED),
        *await repo.list(status=FactStatus.CONFIRMED),
    ]
    return sorted(facts, key=lambda fact: (_FACT_KEY_ORDER[fact.key], fact.id))


class DeadlineEntry(ViewModel):
    kind: Literal["deadline"]
    id: UUID
    deadline_kind: DeadlineKind
    status: DeadlineStatus
    due: DueDate
    source_decision_id: UUID | None
    # Empty for an exact date; otherwise an estimate and why (ADR-0018).
    assumptions: list[DeadlineAssumption]
    # When the next reminder is sent (UTC); None when none is scheduled (ADR-0019).
    next_reminder_at: AwareDatetime | None
    actions: list[UserAction]


class ObligationEntry(ViewModel):
    kind: Literal["obligation"]
    id: UUID
    obligation_kind: ObligationKind
    # iCalendar RRULE, e.g. "FREQ=MONTHLY;BYMONTHDAY=1".
    recurrence: str
    due: DueDate
    source: ObjectRef | None
    # When the next reminder is sent (UTC); None when none is scheduled (ADR-0019).
    next_reminder_at: AwareDatetime | None


class DraftReplyEntry(ViewModel):
    """The date a reply to a submitted draft is due; `id` is the draft's."""

    kind: Literal["draft_reply"]
    id: UUID
    draft_type: DraftType
    status: DraftStatus
    due: DueDate


TimelineEntry = Annotated[
    DeadlineEntry | ObligationEntry | DraftReplyEntry, Field(discriminator="kind")
]

_KIND_ORDER = {"deadline": 0, "obligation": 1, "draft_reply": 2}


def entry_order(entry: DeadlineEntry | ObligationEntry | DraftReplyEntry) -> tuple[date, int, UUID]:
    return (entry.due.value, _KIND_ORDER[entry.kind], entry.id)


async def deadline_entries(
    ctx: ViewContext,
    deadlines: list[Deadline],
    reminders: Mapping[ObjectRef, datetime] | None = None,
) -> list[DeadlineEntry]:
    """`reminders` from `next_reminders`, when the view has read them already."""
    if reminders is None:
        reminders = await next_reminders(ctx)
    return [
        DeadlineEntry(
            kind="deadline",
            id=deadline.id,
            deadline_kind=deadline.kind,
            status=deadline.status,
            due=ctx.due(deadline.due_date, ProvenanceKind.CALCULATED),
            source_decision_id=deadline.source_decision_id,
            assumptions=deadline_assumptions(deadline),
            next_reminder_at=reminders.get(ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)),
            actions=deadline_actions(deadline.status),
        )
        for deadline in deadlines
    ]


async def next_reminders(ctx: ViewContext) -> dict[ObjectRef, datetime]:
    """The earliest send time of each object's scheduled reminders, in one read. A reminder
    whose time has come but the worker hasn't sent yet still counts."""
    earliest: dict[ObjectRef, datetime] = {}
    scheduled = await ctx.repo(NotificationRepository).list(status=NotificationStatus.SCHEDULED)
    for notification in scheduled:
        about = notification.object_ref
        if about not in earliest or notification.send_at < earliest[about]:
            earliest[about] = notification.send_at
    return earliest


def deadline_assumptions(deadline: Deadline) -> list[DeadlineAssumption]:
    """The assumptions the engine stored with the deadline's inputs (task 4.5); none for a
    deadline made without them."""
    stored = deadline.rule_inputs.get("assumptions")
    if not isinstance(stored, list):
        return []
    # A value the enum no longer has (a rename) is left out rather than failing every view.
    known = {member.value for member in DeadlineAssumption}
    return [DeadlineAssumption(value) for value in stored if value in known]


def obligation_entry(
    ctx: ViewContext,
    obligation: Obligation,
    next_due: date,
    reminders: Mapping[ObjectRef, datetime],
) -> ObligationEntry:
    return ObligationEntry(
        kind="obligation",
        id=obligation.id,
        obligation_kind=obligation.kind,
        recurrence=obligation.recurrence,
        due=ctx.due(next_due, ProvenanceKind.CALCULATED),
        source=obligation.source,
        next_reminder_at=reminders.get(ObjectRef(type=ObjectType.OBLIGATION, id=obligation.id)),
    )


def draft_reply_entry(ctx: ViewContext, draft: Draft, reply_due: date) -> DraftReplyEntry:
    return DraftReplyEntry(
        kind="draft_reply",
        id=draft.id,
        draft_type=draft.type,
        status=draft.status,
        due=ctx.due(reply_due, ProvenanceKind.CALCULATED),
    )


# A dismissed deadline is gone from the user's view: "You won't be reminded."
_SHOWN_DEADLINES = frozenset(set(DeadlineStatus) - {DeadlineStatus.DISMISSED})


async def shown_deadlines(ctx: ViewContext) -> list[Deadline]:
    deadlines = await ctx.repo(DeadlineRepository).list()
    return [deadline for deadline in deadlines if deadline.status in _SHOWN_DEADLINES]


class DecisionSummary(ViewModel):
    id: UUID
    document_id: UUID
    # Empty only on a proposed decision whose value the review asks for (ADR-0016).
    authority: Authority | None
    benefit: BenefitCode | None
    decision_date: Sourced[date] | None
    status: DecisionStatus


def decision_provenance(decision: Decision, field: DecisionField) -> ProvenanceKind:
    """A value the user corrected in the review is told by the user, not read (ADR-0016)."""
    if field in decision.corrected_fields:
        return ProvenanceKind.USER
    return ProvenanceKind.DOCUMENT


def decision_date(decision: Decision) -> Sourced[date] | None:
    if decision.decision_date is None:
        return None
    return Sourced[date](
        value=decision.decision_date,
        provenance=decision_provenance(decision, DecisionField.DECISION_DATE),
    )


class DecisionEvent(ViewModel):
    """A decision in force or superseded, on its decision date as reviewed."""

    kind: Literal["decision"]
    id: UUID
    document_id: UUID
    decision_date: Sourced[date]
    authority: Authority
    benefit: BenefitCode
    status: DecisionStatus


class DocumentEvent(ViewModel):
    """A received document, in any status; `received_on` is its Helsinki date."""

    kind: Literal["document"]
    id: UUID
    document_type: DocumentType
    status: DocumentStatus
    failure_reason: DocumentFailureReason | None
    received_on: date


TimelineEvent = Annotated[DecisionEvent | DocumentEvent, Field(discriminator="kind")]

# A proposed decision's values aren't reviewed yet and a dismissed one is gone from the user's
# view; a superseded one is still part of the case's history.
_DECISIONS_AS_EVENTS = frozenset({DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED})
_EVENT_KIND_ORDER = {"decision": 0, "document": 1}


def _event_order(event: DecisionEvent | DocumentEvent) -> tuple[date, int, UUID]:
    day = event.decision_date.value if event.kind == "decision" else event.received_on
    return (day, _EVENT_KIND_ORDER[event.kind], event.id)


def _decision_event(decision: Decision) -> DecisionEvent | None:
    shown = decision_date(decision)
    # In force the domain requires all three; the check only narrows the types.
    if shown is None or decision.authority is None or decision.benefit is None:
        return None
    return DecisionEvent(
        kind="decision",
        id=decision.id,
        document_id=decision.document_id,
        decision_date=shown,
        authority=decision.authority,
        benefit=decision.benefit,
        status=decision.status,
    )


def _document_event(document: Document) -> DocumentEvent:
    return DocumentEvent(
        kind="document",
        id=document.id,
        document_type=document.type,
        status=document.status,
        failure_reason=document.failure_reason,
        received_on=document.received_at.astimezone(HELSINKI).date(),
    )


async def timeline_events(ctx: ViewContext) -> list[DecisionEvent | DocumentEvent]:
    """Decisions and received documents by date, then a decision before a document."""
    events: list[DecisionEvent | DocumentEvent] = []
    for decision in await ctx.repo(DecisionRepository).list():
        if decision.status in _DECISIONS_AS_EVENTS:
            event = _decision_event(decision)
            if event is not None:
                events.append(event)
    events.extend(_document_event(d) for d in await ctx.repo(DocumentRepository).list())
    return sorted(events, key=_event_order)


def decision_summary(decision: Decision) -> DecisionSummary:
    return DecisionSummary(
        id=decision.id,
        document_id=decision.document_id,
        authority=decision.authority,
        benefit=decision.benefit,
        decision_date=decision_date(decision),
        status=decision.status,
    )
