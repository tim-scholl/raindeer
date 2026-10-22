"""advance_obligations: the daily job moves the user's obligations past their date on (system
only, ADR-0019).

An active obligation whose `next_due` is before today in Helsinki moves to its first occurrence
on or after today and gets that date's reminders. The earlier date's reminders still scheduled
are cancelled: their times have passed, and sending one now would remind the user of a date
already gone (as `mark_deadlines_missed` does for a deadline). One due today waits for
tomorrow's run.
"""

from collections.abc import Sequence

from raindeer.commands import _reminders as reminders
from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._obligations import about, due_from, obligation_ref
from raindeer.db.repositories import ObligationRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef


class AdvanceObligations(CommandInput):
    """No input: the command reads the user's active obligations."""


@command("advance_obligations", input=AdvanceObligations, actors={ActorKind.SYSTEM})
async def advance_obligations(
    ctx: CommandContext, input: AdvanceObligations
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    repository = ObligationRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for obligation in await repository.list_due_before_for_update(ctx.today):
        next_due = due_from(obligation, ctx.today)
        advanced = obligation.evolve(next_due=next_due, updated_at=touched_at(ctx, obligation))
        await repository.update(advanced)
        refs.append(obligation_ref(advanced))
        refs.extend(await reminders.cancel(ctx, about(advanced)))
        refs.extend(await reminders.schedule(ctx, about(advanced), next_due))
    return refs
