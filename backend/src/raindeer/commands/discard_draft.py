"""discard_draft: a draft in `drafting` or `ready` becomes `discarded` (user; an agent proposes,
ADR-0025).

An agent's call runs directly only for a draft an agent created in the same chat thread;
otherwise it records a proposal the user accepts, so the handler deals with proposals itself.
The contract is published in task 7.1; the handler lands in task 7.7 and answers
`not_implemented` until then.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    NotImplementedYetError,
    command,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef


class DiscardDraft(CommandInput):
    draft_id: UUID


@command(
    "discard_draft",
    input=DiscardDraft,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def discard_draft(ctx: CommandContext, input: DiscardDraft) -> Sequence[ResultRef]:
    raise NotImplementedYetError("discard_draft lands in task 7.7")
