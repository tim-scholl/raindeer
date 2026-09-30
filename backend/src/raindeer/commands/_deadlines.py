"""What the deadline commands share: the status change, the agent's proposal and the inbox.

A deadline's date and rule come from the deadline engine and are never changed here; these
commands only move its status. When the user resolves a deadline, the findings that asked for
that leave the inbox (ADR-0008).
"""

from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._findings import finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, record_proposal
from raindeer.db.repositories import DeadlineRepository, FindingRepository, NotFoundError
from raindeer.domain.findings import AgentProposalPayload, DeadlineFoundPayload
from raindeer.domain.lifecycles import DEADLINE_LIFECYCLE
from raindeer.domain.models import Deadline, Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FindingStatus

TRACK_DEADLINE = "track_deadline"
DISMISS_DEADLINE = "dismiss_deadline"
COMPLETE_DEADLINE = "complete_deadline"
# The deadline commands an agent's proposal can name as its follow-up.
_PROPOSABLE = frozenset({TRACK_DEADLINE, DISMISS_DEADLINE})


def deadline_ref(deadline: Deadline) -> ResultRef:
    return ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status=deadline.status.value)


async def load_deadline(ctx: CommandContext, deadline_id: UUID) -> Deadline:
    deadline = await DeadlineRepository(ctx.session, ctx.cipher).get_for_update(deadline_id)
    if deadline is None:
        raise NotFoundError(f"no deadline {deadline_id} for this user")
    return deadline


async def resolve_deadline(
    ctx: CommandContext, command: str, deadline_id: UUID, target: DeadlineStatus
) -> list[ResultRef]:
    """Move the deadline to `target` for the user; for an agent, only propose `command`.

    The agent's call is checked like the user's, so the inbox never gets a proposal for a
    deadline that doesn't exist or can't make that step.
    """
    await lock_case_file(ctx)
    deadline = await load_deadline(ctx, deadline_id)
    status = DEADLINE_LIFECYCLE.transition(deadline.status, target)
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    if ctx.proposing:
        proposal = await record_proposal(
            ctx, command, {"deadline_id": str(deadline.id)}, related=[about]
        )
        return [proposal]
    changed = deadline.evolve(status=status, updated_at=touched_at(ctx, deadline))
    await DeadlineRepository(ctx.session, ctx.cipher).update(changed)
    return [deadline_ref(changed), *await _clear_inbox(ctx, about, command)]


def _asked_for(finding: Finding, about: ObjectRef) -> str | None:
    """The deadline command this finding asks the user for, if it is about this deadline."""
    payload = finding.payload
    if isinstance(payload, DeadlineFoundPayload):
        # The card the deadline engine leaves: it waits for "Track".
        return TRACK_DEADLINE if payload.deadline == about else None
    if isinstance(payload, AgentProposalPayload) and payload.command in _PROPOSABLE:
        return payload.command if payload.input == {"deadline_id": str(about.id)} else None
    return None


async def _clear_inbox(ctx: CommandContext, about: ObjectRef, command: str) -> list[ResultRef]:
    """The user has decided: findings that asked for `command` are accepted, the deadline's
    other cards and proposals are dismissed."""
    refs: list[ResultRef] = []
    findings = FindingRepository(ctx.session, ctx.cipher)
    for finding in await findings.list_new_about_for_update(about):
        asked = _asked_for(finding, about)
        if asked is None:
            continue
        outcome = FindingStatus.ACCEPTED if asked == command else FindingStatus.DISMISSED
        refs.append(finding_ref(await resolve_finding(ctx, finding, outcome)))
    return refs
