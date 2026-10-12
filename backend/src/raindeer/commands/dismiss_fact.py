"""dismiss_fact: the user rejects a proposed fact (user only, ADR-0008).

An agent's proposal to confirm the fact leaves the inbox as dismissed.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._facts import dismiss, load_fact, request_recomputation
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef


class DismissFact(CommandInput):
    fact_id: UUID


@command("dismiss_fact", input=DismissFact, actors={ActorKind.USER})
async def dismiss_fact(ctx: CommandContext, input: DismissFact) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    refs = await dismiss(ctx, await load_fact(ctx, input.fact_id))
    request_recomputation(ctx)
    return refs
