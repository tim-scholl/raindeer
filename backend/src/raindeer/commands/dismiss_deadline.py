"""dismiss_deadline: the user drops a proposed or tracked deadline (an agent proposes; ADR-0008).

The deadline's card and a proposal to track it leave the inbox as dismissed, an agent's
proposal to dismiss it as accepted.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._deadlines import DISMISS_DEADLINE, resolve_deadline
from raindeer.commands._framework import AgentMode, CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DeadlineStatus


class DismissDeadline(CommandInput):
    deadline_id: UUID


@command(
    DISMISS_DEADLINE,
    input=DismissDeadline,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def dismiss_deadline(ctx: CommandContext, input: DismissDeadline) -> Sequence[ResultRef]:
    return await resolve_deadline(
        ctx, DISMISS_DEADLINE, input.deadline_id, DeadlineStatus.DISMISSED
    )
