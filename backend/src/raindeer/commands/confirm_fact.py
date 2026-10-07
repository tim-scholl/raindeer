"""confirm_fact: the user accepts a proposed fact (user only, ADR-0008).

The key's previous confirmed fact is superseded, and an agent's proposal to confirm this fact
leaves the inbox as accepted.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._facts import (
    close_proposals,
    fact_ref,
    load_fact,
    request_recomputation,
    supersede_open,
)
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import fact_month
from raindeer.domain.lifecycles import FACT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus


class ConfirmFact(CommandInput):
    fact_id: UUID


@command("confirm_fact", input=ConfirmFact, actors={ActorKind.USER})
async def confirm_fact(ctx: CommandContext, input: ConfirmFact) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    fact = await load_fact(ctx, input.fact_id)
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.CONFIRMED)
    month = fact_month(fact.key, fact.valid_from)
    replaced, refs = await supersede_open(ctx, fact.key, month=month, proposals=False)
    confirmed = fact.evolve(
        status=status,
        # Nothing replaced: a pointer the proposed fact already had stays.
        supersedes_id=replaced or fact.supersedes_id,
        updated_at=touched_at(ctx, fact),
    )
    await FactRepository(ctx.session, ctx.cipher).update(confirmed)
    refs.append(fact_ref(confirmed))
    refs += await close_proposals(ctx, fact.id, FindingStatus.ACCEPTED)
    request_recomputation(ctx)
    return refs
