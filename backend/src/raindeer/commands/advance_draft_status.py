"""advance_draft_status: the user moves a draft along its lifecycle (user only, ADR-0008).

One step at a time: drafting ⇄ ready → submitted → awaiting → answered. Only the user knows
what they sent and what came back, so an agent can't even propose a step. The reply date stays
empty until the deadline engine computes it (phase 4).
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._drafts import draft_ref, load_draft
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus


class AdvanceDraftStatus(CommandInput):
    draft_id: UUID
    # The status to move to; `ready` has two ways on, so the target is always named.
    status: DraftStatus


@command("advance_draft_status", input=AdvanceDraftStatus, actors={ActorKind.USER})
async def advance_draft_status(
    ctx: CommandContext, input: AdvanceDraftStatus
) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    status = DRAFT_LIFECYCLE.transition(draft.status, input.status)
    at = touched_at(ctx, draft)
    changed = draft.evolve(
        status=status,
        # The time the user said they sent it, not a time the authority confirmed.
        submitted_at=at if status is DraftStatus.SUBMITTED else draft.submitted_at,
        updated_at=at,
    )
    await DraftRepository(ctx.session, ctx.cipher).update(changed)
    return [draft_ref(changed)]
