"""generate_draft_text: the drafter writes a draft's `drafted` fields as verified claims (user;
an agent's call runs directly, ADR-0025).

It marks the draft's text `preparing` and enqueues the drafter as a worker job (ADR-0025
amendment 2026-11-02). Refuses a draft without the source its spec requires. The contract is
published in task 7.1; the handler lands in task 7.14 and answers `not_implemented` until then.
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


class GenerateDraftText(CommandInput):
    draft_id: UUID


@command(
    "generate_draft_text",
    input=GenerateDraftText,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def generate_draft_text(ctx: CommandContext, input: GenerateDraftText) -> Sequence[ResultRef]:
    raise NotImplementedYetError("generate_draft_text lands in task 7.14")
