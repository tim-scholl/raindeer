"""What the finding commands, and the commands that add or clear findings, share."""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import FindingRepository, NotFoundError
from raindeer.domain.findings import FindingKind, FindingPayload, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.lifecycles import FINDING_LIFECYCLE, InvalidTransition
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FindingStatus


def finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


async def load_finding(ctx: CommandContext, finding_id: UUID) -> Finding:
    finding = await FindingRepository(ctx.session, ctx.cipher).get_for_update(finding_id)
    if finding is None:
        raise NotFoundError(f"no finding {finding_id} for this user")
    return finding


def check_user_may_resolve(finding: Finding, outcome: FindingStatus) -> None:
    """A `document_review` finding leaves the inbox only through `review_document`: accepting
    or dismissing the card alone would leave the document unreviewed (task 3.12)."""
    if finding.kind is FindingKind.DOCUMENT_REVIEW:
        raise InvalidTransition(FINDING_LIFECYCLE.name, finding.status, outcome)


async def resolve_finding(ctx: CommandContext, finding: Finding, outcome: FindingStatus) -> Finding:
    """Take a locked finding out of the inbox as accepted or dismissed."""
    resolved = finding.evolve(
        status=FINDING_LIFECYCLE.transition(finding.status, outcome),
        updated_at=touched_at(ctx, finding),
    )
    await FindingRepository(ctx.session, ctx.cipher).update(resolved)
    return resolved


async def add_system_finding(
    ctx: CommandContext,
    payload: FindingPayload,
    severity: Severity,
    related: Sequence[ObjectRef],
) -> Finding | None:
    """Add a finding the system raises, unless one of the same kind about the same objects
    (and the same period, where the payload has one) is still in the inbox (ADR-0016).

    Returns the new finding, or None when an open one already says the same.
    """
    findings = FindingRepository(ctx.session, ctx.cipher)
    for existing in await findings.list_new_of_kind_for_update(payload.kind):
        same_objects = set(existing.related_objects) == set(related)
        # Of the payloads, only IncomeMismatchPayload has a period (one finding per period).
        same_period = getattr(existing.payload, "period", None) == getattr(payload, "period", None)
        if same_objects and same_period:
            return None
    finding = Finding(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=payload.kind,
        severity=severity,
        payload=payload,
        related_objects=tuple(related),
        status=FindingStatus.NEW,
    )
    await findings.add(finding)
    return finding
