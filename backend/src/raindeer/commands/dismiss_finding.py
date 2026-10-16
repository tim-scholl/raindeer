"""dismiss_finding: the user removes a finding from the inbox (user only, ADR-0008).

Only the finding changes. What it was about stays as it is: a proposed fact or deadline is
still there for the user to resolve with that object's own commands.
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
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FindingStatus


class DismissFinding(CommandInput):
    finding_id: UUID


@command("dismiss_finding", input=DismissFinding, actors={ActorKind.USER})
async def dismiss_finding(ctx: CommandContext, input: DismissFinding) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    finding = await load_finding(ctx, input.finding_id)
    check_user_may_resolve(finding, FindingStatus.DISMISSED)
    dismissed = await resolve_finding(ctx, finding, FindingStatus.DISMISSED)
    return [finding_ref(dismissed)]
