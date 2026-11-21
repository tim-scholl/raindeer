"""GET /v1/now: the findings inbox, what's coming up, the benefit summary and open drafts.

Rules chosen in task 1.9 (owner review in STATUS.md):
- inbox: findings with status `new`, most severe first, then newest first; a "deadline found"
  (or study aid "income limit at risk") card offers track and dismiss on its deadline while that
  deadline is proposed;
- coming up: tracked deadlines (overdue ones too), active obligations and replies still awaited
  from today on, by date, at most `COMING_UP_LIMIT`; `open_deadline_count` counts every tracked
  deadline;
- expected total: the sum of the `paid` and `changed` benefits' monthly amounts, `calculated`;
- drafts needing action: `drafting` and `ready`;
- reminders (task 4.9): per tracked deadline or active obligation, the latest in-app reminder
  sent for its current due date, by due date.
"""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from raindeer.db.repositories import (
    DeadlineRepository,
    DraftRepository,
    FindingRepository,
    NotificationRepository,
    ObligationRepository,
)
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    CalculationDiffersPayload,
    DeadlineFoundPayload,
    DocumentReviewPayload,
    FindingKind,
    Identifier,
    IncomeLimitAtRiskPayload,
    IncomeMismatchPayload,
    NewDecisionPayload,
    PossibleEntitlementPayload,
    RuleChangePayload,
    Severity,
)
from raindeer.domain.kinds import NotificationChannel
from raindeer.domain.models import Finding, Notification
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    BenefitStatus,
    DeadlineStatus,
    DraftStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
)
from raindeer.domain.values import Money
from raindeer.engines.deadlines.reminders import reminded_due_date
from raindeer.queries._items import (
    DeadlineEntry,
    DraftReplyEntry,
    ObligationEntry,
    TimelineEntry,
)
from raindeer.queries._view import (
    DueDate,
    Sourced,
    UserAction,
    ViewContext,
    ViewModel,
    deadline_actions,
    finding_actions,
)
from raindeer.queries.benefits import (
    BenefitSummary,
    amount_monthly,
    sorted_benefits,
    stored_assessment,
)
from raindeer.queries.timeline import timeline_entries

COMING_UP_LIMIT = 5
_SEVERITY_ORDER = {Severity.URGENT: 0, Severity.ATTENTION: 1, Severity.INFO: 2}
_COUNTED_BENEFITS = frozenset({BenefitStatus.PAID, BenefitStatus.CHANGED})
_NEEDS_ACTION = frozenset({DraftStatus.DRAFTING, DraftStatus.READY})
_AWAITING_REPLY = frozenset({DraftStatus.SUBMITTED, DraftStatus.AWAITING})
_DEADLINE_CARD_ACTIONS = frozenset({UserAction.TRACK_DEADLINE, UserAction.DISMISS_DEADLINE})


class AgentProposalView(ViewModel):
    """An agent's proposal without the stored command input; the object it is about is in the
    finding's `related_objects`."""

    kind: Literal[FindingKind.AGENT_PROPOSAL]
    agent: Identifier
    command: Identifier


FindingPayloadView = Annotated[
    NewDecisionPayload
    | IncomeMismatchPayload
    | DeadlineFoundPayload
    | PossibleEntitlementPayload
    | RuleChangePayload
    | AgentProposalView
    | DocumentReviewPayload
    | CalculationDiffersPayload
    | IncomeLimitAtRiskPayload,
    Field(discriminator="kind"),
]


class FindingItem(ViewModel):
    id: UUID
    kind: FindingKind
    severity: Severity
    # Rendered through i18n by kind (ADR-0011); amounts and dates in it come from engines.
    payload: FindingPayloadView
    # Model-written text only; None for system findings.
    title: str | None
    body: str | None
    related_objects: list[ObjectRef]
    created_at: AwareDatetime
    # The card's buttons and the object they act on: the finding itself, or for a "deadline
    # found" or "income limit at risk" card its proposed deadline (track or dismiss; task 1.7
    # notes, ADR-0034).
    actions: list[UserAction]
    actions_on: ObjectRef


class DraftSummary(ViewModel):
    id: UUID
    type: DraftType
    status: DraftStatus
    updated_at: AwareDatetime


class ReminderItem(ViewModel):
    """A reminder sent in the app (ADR-0019); `id` is the notification's."""

    id: UUID
    # The tracked deadline or active obligation it is about.
    about: ObjectRef
    due: DueDate
    # How many days before `due` it was sent for: 14, 7, 3 or 1.
    lead_days: int
    sent_at: AwareDatetime


class NowView(ViewModel):
    today: date
    findings: list[FindingItem]
    open_deadline_count: int
    coming_up: list[TimelineEntry]
    benefits: list[BenefitSummary]
    expected_monthly_total: Sourced[Money] | None
    drafts_needing_action: list[DraftSummary]
    reminders: list[ReminderItem]


def _payload_view(finding: Finding) -> FindingPayloadView:
    payload = finding.payload
    if payload.kind is FindingKind.AGENT_PROPOSAL:
        return AgentProposalView(kind=payload.kind, agent=payload.agent, command=payload.command)
    return payload


def _card_actions(
    finding: Finding, deadline_statuses: dict[UUID, DeadlineStatus]
) -> tuple[list[UserAction], ObjectRef]:
    """Accepting a "deadline found" finding only marks it accepted (task 1.7), so its card
    tracks or dismisses the deadline, whose commands then clear the card; so does the study aid's
    "income limit at risk" card with its return deadline (ADR-0034). A "document review" card
    leads to its document; only the review clears it (ADR-0016)."""
    payload = finding.payload
    if payload.kind is FindingKind.DOCUMENT_REVIEW:
        return [], payload.document
    if (
        isinstance(payload, DeadlineFoundPayload | IncomeLimitAtRiskPayload)
        and deadline_statuses.get(payload.deadline.id) is DeadlineStatus.PROPOSED
    ):
        actions = deadline_actions(DeadlineStatus.PROPOSED)
        return [a for a in actions if a in _DEADLINE_CARD_ACTIONS], payload.deadline
    # Otherwise (the deadline was resolved without clearing the card, or is missing) the card
    # is cleared like any other finding.
    return finding_actions(finding.status), ObjectRef(type=ObjectType.FINDING, id=finding.id)


def finding_item(finding: Finding, deadline_statuses: dict[UUID, DeadlineStatus]) -> FindingItem:
    actions, actions_on = _card_actions(finding, deadline_statuses)
    return FindingItem(
        id=finding.id,
        kind=finding.kind,
        severity=finding.severity,
        payload=_payload_view(finding),
        title=finding.title,
        body=finding.body,
        related_objects=list(finding.related_objects),
        created_at=finding.created_at,
        actions=actions,
        actions_on=actions_on,
    )


async def _inbox(ctx: ViewContext) -> list[FindingItem]:
    findings = await ctx.repo(FindingRepository).list(status=FindingStatus.NEW)
    deadline_statuses = {d.id: d.status for d in await ctx.repo(DeadlineRepository).list()}
    # Newest first, then a stable sort puts the most severe first.
    findings.sort(key=lambda finding: (finding.created_at, finding.id), reverse=True)
    findings.sort(key=lambda finding: _SEVERITY_ORDER[finding.severity])
    return [finding_item(finding, deadline_statuses) for finding in findings]


def _is_coming_up(entry: DeadlineEntry | ObligationEntry | DraftReplyEntry, today: date) -> bool:
    if isinstance(entry, DeadlineEntry):
        return entry.status is DeadlineStatus.TRACKED
    if isinstance(entry, DraftReplyEntry) and entry.status not in _AWAITING_REPLY:
        return False
    return entry.due.value >= today


def _expected_total(summaries: list[BenefitSummary]) -> Sourced[Money] | None:
    amounts = [
        summary.amount_monthly.value
        for summary in summaries
        if summary.status in _COUNTED_BENEFITS and summary.amount_monthly is not None
    ]
    if not amounts:
        return None
    return Sourced[Money](value=sum(amounts, Money.zero()), provenance=ProvenanceKind.CALCULATED)


async def _reminders(ctx: ViewContext) -> list[ReminderItem]:
    """The latest sent in-app reminder of each open object, for the date it is due now: an
    obligation that has moved on leaves the earlier date's reminders out."""
    due_dates: dict[ObjectRef, date] = {}
    for deadline in await ctx.repo(DeadlineRepository).list(status=DeadlineStatus.TRACKED):
        due_dates[ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)] = deadline.due_date
    for obligation in await ctx.repo(ObligationRepository).list(status=ObligationStatus.ACTIVE):
        if obligation.next_due is not None:
            ref = ObjectRef(type=ObjectType.OBLIGATION, id=obligation.id)
            due_dates[ref] = obligation.next_due
    latest: dict[ObjectRef, Notification] = {}
    for notification in await ctx.repo(NotificationRepository).list(status=NotificationStatus.SENT):
        about = notification.object_ref
        if notification.channel is not NotificationChannel.IN_APP or due_dates.get(
            about
        ) != reminded_due_date(notification.lead_days, notification.send_at):
            continue
        shown = latest.get(about)
        if shown is None or (shown.send_at, shown.id) < (notification.send_at, notification.id):
            latest[about] = notification
    items = [
        ReminderItem(
            id=notification.id,
            about=about,
            due=ctx.due(due_dates[about], ProvenanceKind.CALCULATED),
            lead_days=notification.lead_days,
            sent_at=notification.sent_at,
        )
        for about, notification in latest.items()
        if notification.sent_at is not None
    ]
    return sorted(items, key=lambda item: (item.due.value, item.sent_at, item.id))


async def load_now(ctx: ViewContext) -> NowView:
    entries = await timeline_entries(ctx)
    coming_up = [entry for entry in entries if _is_coming_up(entry, ctx.today)]
    tracked = [
        entry
        for entry in entries
        if isinstance(entry, DeadlineEntry) and entry.status is DeadlineStatus.TRACKED
    ]
    benefits = [
        BenefitSummary(
            id=benefit.id,
            benefit_code=benefit.benefit_code,
            status=benefit.status,
            amount_monthly=amount_monthly(benefit, stored_assessment(benefit)),
        )
        for benefit in await sorted_benefits(ctx)
    ]
    drafts = [
        DraftSummary(id=d.id, type=d.type, status=d.status, updated_at=d.updated_at)
        for d in sorted(
            await ctx.repo(DraftRepository).list(),
            key=lambda d: (d.updated_at, d.id),
            reverse=True,
        )
        if d.status in _NEEDS_ACTION
    ]
    return NowView(
        today=ctx.today,
        findings=await _inbox(ctx),
        open_deadline_count=len(tracked),
        coming_up=coming_up[:COMING_UP_LIMIT],
        benefits=benefits,
        expected_monthly_total=_expected_total(benefits),
        drafts_needing_action=drafts,
        reminders=await _reminders(ctx),
    )
