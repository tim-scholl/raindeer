"""Propose semantics: an agent's call becomes a finding the user can accept (ADR-0008)."""

from collections.abc import Mapping, Sequence

from pydantic import JsonValue

from raindeer.commands._framework.context import CommandContext
from raindeer.commands._framework.locks import lock_user
from raindeer.commands._framework.registry import CommandInput
from raindeer.db.repositories import FindingRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FindingStatus


async def record_proposal(
    ctx: CommandContext,
    command: str,
    input: CommandInput | Mapping[str, JsonValue],
    *,
    related: Sequence[ObjectRef] = (),
) -> ResultRef:
    """Add an `agent_proposal` finding holding the follow-up command and its input.

    `accept_finding` later dispatches that command as the user. `related` lists objects the
    proposal is about, e.g. the `proposed` fact it would confirm.
    """
    if ctx.actor.kind is not ActorKind.AGENT:
        raise RuntimeError("only an agent's call records a proposal")
    # Like every write; without it a proposal could land after delete_account.
    await lock_user(ctx.session, ctx.user_id)
    data = input.model_dump(mode="json") if isinstance(input, CommandInput) else dict(input)
    finding = Finding(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=FindingKind.AGENT_PROPOSAL,
        severity=Severity.INFO,
        payload=AgentProposalPayload(agent=ctx.actor.id, command=command, input=data),
        related_objects=tuple(related),
        status=FindingStatus.NEW,
    )
    await FindingRepository(ctx.session, ctx.cipher).add(finding)
    ctx.note_proposal()
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)
