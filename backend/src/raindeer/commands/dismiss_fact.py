"""dismiss_fact: the user rejects a proposed fact (user only, ADR-0008).

An agent's proposal to confirm the fact leaves the inbox as dismissed.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._facts import (
    close_proposals,
    fact_ref,
    load_fact,
    request_recomputation,
)
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import FACT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus


class DismissFact(CommandInput):
    fact_id: UUID


@command("dismiss_fact", input=DismissFact, actors={ActorKind.USER})
async def dismiss_fact(ctx: CommandContext, input: DismissFact) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    fact = await load_fact(ctx, input.fact_id)
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.DISMISSED)
    dismissed = fact.evolve(status=status, updated_at=touched_at(ctx, fact))
    await FactRepository(ctx.session, ctx.cipher).update(dismissed)
    refs = [fact_ref(dismissed)]
    refs += await close_proposals(ctx, fact.id, FindingStatus.DISMISSED)
    request_recomputation(ctx)
    return refs
