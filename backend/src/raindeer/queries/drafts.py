"""GET /v1/drafts: every draft with its text, status steps and dates.

`submitted_at` is when the user marked the draft submitted, not a confirmed delivery (task 1.8).
`reply_due` is set by the deadline engine on submitting, for a type its table has a period for
(task 4.11); otherwise empty.
"""

from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, JsonValue

from raindeer.db.repositories import DraftRepository
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import DraftStatus
from raindeer.queries._view import (
    DueDate,
    Sourced,
    UserAction,
    ViewContext,
    ViewModel,
    draft_actions,
    draft_next_statuses,
)


class DraftItem(ViewModel):
    id: UUID
    type: DraftType
    status: DraftStatus
    # Field name to text; names and per-type checks come with the catalog specs (phase 7).
    fields: dict[str, str]
    body: str | None
    translation: str | None
    source_object: ObjectRef | None
    submitted_at: Sourced[AwareDatetime] | None
    reply_due: DueDate | None
    # Targets advance_draft_status accepts now.
    next_statuses: list[DraftStatus]
    actions: list[UserAction]
    created_at: AwareDatetime
    updated_at: AwareDatetime


class DraftsView(ViewModel):
    drafts: list[DraftItem]


def _texts(fields: dict[str, JsonValue]) -> dict[str, str]:
    """The draft commands store only text; anything else is a broken invariant."""
    texts = {}
    for name, value in fields.items():
        if not isinstance(value, str):
            raise TypeError("a draft field holds something other than text")
        texts[name] = value
    return texts


def draft_item(ctx: ViewContext, draft: Draft) -> DraftItem:
    submitted_at = None
    if draft.submitted_at is not None:
        submitted_at = Sourced[datetime](value=draft.submitted_at, provenance=ProvenanceKind.USER)
    reply_due = None
    if draft.reply_due is not None:
        reply_due = ctx.due(draft.reply_due, ProvenanceKind.CALCULATED)
    return DraftItem(
        id=draft.id,
        type=draft.type,
        status=draft.status,
        fields=_texts(draft.fields),
        body=draft.body,
        translation=draft.translation,
        source_object=draft.source_object,
        submitted_at=submitted_at,
        reply_due=reply_due,
        next_statuses=draft_next_statuses(draft.status),
        actions=draft_actions(draft.status),
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


async def load_drafts(ctx: ViewContext) -> DraftsView:
    """Most recently changed first."""
    drafts = await ctx.repo(DraftRepository).list()
    drafts.sort(key=lambda draft: (draft.updated_at, draft.id), reverse=True)
    return DraftsView(drafts=[draft_item(ctx, draft) for draft in drafts])
