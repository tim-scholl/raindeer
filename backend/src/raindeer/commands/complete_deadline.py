"""complete_deadline: the user marks a tracked or missed deadline as done (user only, ADR-0008,
ADR-0018).

Only the user knows that they acted, so an agent can't even propose it. Proposals still open
for the deadline leave the inbox as dismissed.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._deadlines import COMPLETE_DEADLINE, resolve_deadline
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DeadlineStatus


class CompleteDeadline(CommandInput):
    deadline_id: UUID


@command(COMPLETE_DEADLINE, input=CompleteDeadline, actors={ActorKind.USER})
async def complete_deadline(ctx: CommandContext, input: CompleteDeadline) -> Sequence[ResultRef]:
    return await resolve_deadline(ctx, COMPLETE_DEADLINE, input.deadline_id, DeadlineStatus.DONE)
