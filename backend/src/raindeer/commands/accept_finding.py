"""accept_finding: the user accepts a finding from the inbox (user only, ADR-0008).

Accepting an agent's proposal runs the command it proposed as the user, in this transaction
and with its own event. Any other finding is only marked accepted: its object, such as the
deadline of a "deadline found" card, is resolved by that object's own commands.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._findings import (
    check_user_may_resolve,
    finding_ref,
    load_finding,
    resolve_finding,
)
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FindingStatus


class AcceptFinding(CommandInput):
    finding_id: UUID


@command("accept_finding", input=AcceptFinding, actors={ActorKind.USER})
async def accept_finding(ctx: CommandContext, input: AcceptFinding) -> Sequence[ResultRef]:
    # The user lock comes before the finding's: the follow-up command takes it too, and
    # locking the finding first could deadlock with a command that starts from the object.
    await lock_case_file(ctx)
    finding = await load_finding(ctx, input.finding_id)
    check_user_may_resolve(finding, FindingStatus.ACCEPTED)
    accepted = await resolve_finding(ctx, finding, FindingStatus.ACCEPTED)
    refs = [finding_ref(accepted)]
    payload = finding.payload
    if isinstance(payload, AgentProposalPayload):
        # The finding is accepted already, so the follow-up finds no open proposal to close
        # and the finding appears once, here. If the follow-up is refused, nothing is written.
        followed_up = await ctx.dispatch_nested(payload.command, payload.input)
        refs += followed_up.objects
    return refs
