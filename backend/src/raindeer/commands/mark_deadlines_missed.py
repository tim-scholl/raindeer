"""mark_deadlines_missed: the daily job marks the user's tracked deadlines past their date as
missed (system only, ADR-0018).

A tracked deadline due before today in Helsinki becomes `missed`: its reminders not yet sent
are cancelled, and its cards and proposals still in the inbox are dismissed, since none asked
for this. One due today stays tracked until tomorrow's run. A proposed deadline past its date
stays proposed: the system doesn't decide for the user. The user can still complete a missed
deadline.
"""

from collections.abc import Sequence
from typing import Final

from raindeer.commands._case import lock_case_file
from raindeer.commands._deadlines import settle
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import DeadlineRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DEADLINE_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DeadlineStatus

MARK_DEADLINES_MISSED: Final = "mark_deadlines_missed"


class MarkDeadlinesMissed(CommandInput):
    """No input: the command reads the user's tracked deadlines."""


@command(MARK_DEADLINES_MISSED, input=MarkDeadlinesMissed, actors={ActorKind.SYSTEM})
async def mark_deadlines_missed(
    ctx: CommandContext, input: MarkDeadlinesMissed
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    repository = DeadlineRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for deadline in await repository.list_tracked_due_before_for_update(ctx.today):
        status = DEADLINE_LIFECYCLE.transition(deadline.status, DeadlineStatus.MISSED)
        refs.extend(await settle(ctx, MARK_DEADLINES_MISSED, deadline, status))
    return refs
