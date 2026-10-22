"""end_obligation: the user ends an active obligation (user only, ADR-0019).

Its reminders not yet sent are cancelled; sent ones stay. An ended obligation stays ended.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands import _reminders as reminders
from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._obligations import about, load_obligation, obligation_ref
from raindeer.db.repositories import ObligationRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import OBLIGATION_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import ObligationStatus


class EndObligation(CommandInput):
    obligation_id: UUID


@command("end_obligation", input=EndObligation, actors={ActorKind.USER})
async def end_obligation(ctx: CommandContext, input: EndObligation) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    obligation = await load_obligation(ctx, input.obligation_id)
    status = OBLIGATION_LIFECYCLE.transition(obligation.status, ObligationStatus.ENDED)
    ended = obligation.evolve(status=status, updated_at=touched_at(ctx, obligation))
    await ObligationRepository(ctx.session, ctx.cipher).update(ended)
    return [obligation_ref(ended), *await reminders.cancel(ctx, about(ended))]
