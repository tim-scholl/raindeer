"""What the finding commands, and the commands that clear findings, share."""

from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import FindingRepository, NotFoundError
from raindeer.domain.lifecycles import FINDING_LIFECYCLE
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import FindingStatus


def finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


async def load_finding(ctx: CommandContext, finding_id: UUID) -> Finding:
    finding = await FindingRepository(ctx.session, ctx.cipher).get_for_update(finding_id)
    if finding is None:
        raise NotFoundError(f"no finding {finding_id} for this user")
    return finding


async def resolve_finding(ctx: CommandContext, finding: Finding, outcome: FindingStatus) -> Finding:
    """Take a locked finding out of the inbox as accepted or dismissed."""
    resolved = finding.evolve(
        status=FINDING_LIFECYCLE.transition(finding.status, outcome),
        updated_at=touched_at(ctx, finding),
    )
    await FindingRepository(ctx.session, ctx.cipher).update(resolved)
    return resolved
