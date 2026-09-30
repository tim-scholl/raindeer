"""What the draft commands share: loading a draft and naming it in a result.

A draft is something the user sends themselves; rAIndeer never submits it. Its status records
how far the user has got, which is why only the user advances it.
"""

from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import DraftRepository, NotFoundError
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectType, ResultRef


def draft_ref(draft: Draft) -> ResultRef:
    return ResultRef(type=ObjectType.DRAFT, id=draft.id, status=draft.status.value)


async def load_draft(ctx: CommandContext, draft_id: UUID) -> Draft:
    """The user's draft, locked for this command: user row first, then the draft (ADR-0008)."""
    await lock_case_file(ctx)
    draft = await DraftRepository(ctx.session, ctx.cipher).get_for_update(draft_id)
    if draft is None:
        raise NotFoundError(f"no draft {draft_id} for this user")
    return draft
