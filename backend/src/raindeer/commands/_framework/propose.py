"""Propose semantics: an agent's call becomes a finding the user can accept (ADR-0008).

A proposal that repeats one still in the inbox gets that finding back instead of a second one
(ADR-0008 amendment 2026-11-03).
"""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pydantic import JsonValue

from raindeer.commands._framework.context import CommandContext, CommandResult
from raindeer.commands._framework.locks import lock_user
from raindeer.commands._framework.registry import AgentMode, CommandInput, CommandSpec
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
    """Add an `agent_proposal` finding holding the follow-up command and its input, or return
    the open one that already proposes exactly that.

    `accept_finding` later dispatches that command as the user. `related` lists objects the
    proposal is about, e.g. the `proposed` fact it would confirm.
    """
    if ctx.actor.kind is not ActorKind.AGENT or not ctx.proposing:
        raise RuntimeError("only an agent's proposing call records a proposal")
    # Like every write; without it a proposal could land after delete_account.
    await lock_user(ctx.session, ctx.user_id)
    data = input.model_dump(mode="json") if isinstance(input, CommandInput) else dict(input)
    for open_one, proposal in await open_proposals(ctx, command):
        if proposal.input == data:
            ref = finding_result(open_one)
            ctx.note_proposal(ref)
            return ref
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
    ref = finding_result(finding)
    ctx.note_proposal(ref)
    return ref


async def open_proposals(
    ctx: CommandContext, command: str
) -> list[tuple[Finding, AgentProposalPayload]]:
    """The `agent_proposal` findings still in the inbox that propose `command`, locked."""
    findings = FindingRepository(ctx.session, ctx.cipher)
    found = []
    for finding in await findings.list_new_of_kind_for_update(FindingKind.AGENT_PROPOSAL):
        payload = finding.payload
        if isinstance(payload, AgentProposalPayload) and payload.command == command:
            found.append((finding, payload))
    return found


def finding_result(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


def lists_open_finding(refs: Iterable[ResultRef]) -> bool:
    return any(
        ref.type is ObjectType.FINDING and ref.status == FindingStatus.NEW.value for ref in refs
    )


def recorded_proposal(spec: CommandSpec[Any], result: CommandResult) -> bool:
    """Whether an agent's call of `spec` was recorded as a proposal rather than run.

    A proposing call lists its proposal's finding in the inbox, and one that acted directly
    lists none there (the dispatcher checks both), so a replayed result answers the same.
    """
    return spec.agent_mode is AgentMode.PROPOSE and lists_open_finding(result.objects)
