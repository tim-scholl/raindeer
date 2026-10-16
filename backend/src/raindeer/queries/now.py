"""GET /v1/now: the findings inbox, what's coming up, the benefit summary and open drafts.

Rules chosen in task 1.9 (owner review in STATUS.md):
- inbox: findings with status `new`, most severe first, then newest first; a "deadline found"
  card offers track and dismiss on its deadline while that deadline is proposed;
- coming up: tracked deadlines (overdue ones too), active obligations and replies still awaited
  from today on, by date, at most `COMING_UP_LIMIT`; `open_deadline_count` counts every tracked
  deadline;
- expected total: the sum of the `paid` and `changed` benefits' monthly amounts, `calculated`;
- drafts needing action: `drafting` and `ready`.
"""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from raindeer.db.repositories import DeadlineRepository, DraftRepository, FindingRepository
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    DeadlineFoundPayload,
    DocumentReviewPayload,
    FindingKind,
    Identifier,
    IncomeMismatchPayload,
    NewDecisionPayload,
    PossibleEntitlementPayload,
    RuleChangePayload,
    Severity,
)
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    BenefitStatus,
    DeadlineStatus,
    DraftStatus,
    FindingStatus,
)
from raindeer.domain.values import Money
from raindeer.queries._items import (
    DeadlineEntry,
    DraftReplyEntry,
    ObligationEntry,
    TimelineEntry,
)
from raindeer.queries._view import (
    Sourced,
    UserAction,
    ViewContext,
    ViewModel,
    deadline_actions,
    finding_actions,
)
from raindeer.queries.benefits import BenefitSummary, amount_monthly, sorted_benefits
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
    | DocumentReviewPayload,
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
    # found" card its proposed deadline (track or dismiss; task 1.7 notes).
    actions: list[UserAction]
    actions_on: ObjectRef


class DraftSummary(ViewModel):
    id: UUID
    type: DraftType
    status: DraftStatus
    updated_at: AwareDatetime


class NowView(ViewModel):
    today: date
    findings: list[FindingItem]
    open_deadline_count: int
    coming_up: list[TimelineEntry]
    benefits: list[BenefitSummary]
    expected_monthly_total: Sourced[Money] | None
    drafts_needing_action: list[DraftSummary]


def _payload_view(finding: Finding) -> FindingPayloadView:
    payload = finding.payload
    if payload.kind is FindingKind.AGENT_PROPOSAL:
        return AgentProposalView(kind=payload.kind, agent=payload.agent, command=payload.command)
    return payload


def _card_actions(
    finding: Finding, deadline_statuses: dict[UUID, DeadlineStatus]
) -> tuple[list[UserAction], ObjectRef]:
    """Accepting a "deadline found" finding only marks it accepted (task 1.7), so its card
    tracks or dismisses the deadline, whose commands then clear the card. A "document review"
    card leads to its document; only the review clears it (ADR-0016)."""
    payload = finding.payload
    if payload.kind is FindingKind.DOCUMENT_REVIEW:
        return [], payload.document
    if (
        payload.kind is FindingKind.DEADLINE_FOUND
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
            amount_monthly=amount_monthly(benefit),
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
    )
