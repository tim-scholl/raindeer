"""advance_draft_status: the user moves a draft along its lifecycle (user only, ADR-0008).

One step at a time: drafting ⇄ ready → submitted → awaiting → answered; discarding is
`discard_draft`'s, which also clears its proposals from the inbox. Only the user knows
what they sent and what came back, so an agent can't even propose a step. Submitting sets the
reply date from the deadline engine, for the draft types its table has a period for (ADR-0018,
task 4.11); the later steps keep it.
"""

from collections.abc import Sequence
from typing import Self
from uuid import UUID

from pydantic import model_validator

from raindeer.commands._case import touched_at
from raindeer.commands._drafts import draft_ref, load_draft
from raindeer.commands._framework import HELSINKI, CommandContext, CommandInput, command
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus
from raindeer.engines.deadlines.replies import reply_due


class AdvanceDraftStatus(CommandInput):
    draft_id: UUID
    # The status to move to; `ready` has two ways on, so the target is always named.
    status: DraftStatus

    @model_validator(mode="after")
    def _not_discarded(self) -> Self:
        if self.status is DraftStatus.DISCARDED:
            raise ValueError("discard_draft discards a draft")
        return self


@command("advance_draft_status", input=AdvanceDraftStatus, actors={ActorKind.USER})
async def advance_draft_status(
    ctx: CommandContext, input: AdvanceDraftStatus
) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    status = DRAFT_LIFECYCLE.transition(draft.status, input.status)
    at = touched_at(ctx, draft)
    submitted = status is DraftStatus.SUBMITTED
    changed = draft.evolve(
        status=status,
        # The time the user said they sent it, not a time the authority confirmed.
        submitted_at=at if submitted else draft.submitted_at,
        reply_due=(
            reply_due(draft.type, at.astimezone(HELSINKI).date()) if submitted else draft.reply_due
        ),
        updated_at=at,
    )
    await DraftRepository(ctx.session, ctx.cipher).update(changed)
    return [draft_ref(changed)]
