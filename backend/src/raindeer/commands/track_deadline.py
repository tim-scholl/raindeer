"""track_deadline: the user starts tracking a proposed deadline (an agent proposes; ADR-0008).

The deadline's card and an agent's proposal to track it leave the inbox as accepted.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._deadlines import TRACK_DEADLINE, resolve_deadline
from raindeer.commands._framework import AgentMode, CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DeadlineStatus


class TrackDeadline(CommandInput):
    deadline_id: UUID


@command(
    TRACK_DEADLINE,
    input=TrackDeadline,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def track_deadline(ctx: CommandContext, input: TrackDeadline) -> Sequence[ResultRef]:
    return await resolve_deadline(ctx, TRACK_DEADLINE, input.deadline_id, DeadlineStatus.TRACKED)
