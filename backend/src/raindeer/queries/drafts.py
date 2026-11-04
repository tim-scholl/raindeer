"""GET /v1/drafts: every draft with its text, status steps and dates; GET /v1/drafts/{id}: one
draft with its fields as the catalog spec types them. Until the specs (task 7.9) and the drafter
(task 7.14) exist, every field is untyped text without claims.

`submitted_at` is when the user marked the draft submitted, not a confirmed delivery (task 1.8).
`reply_due` is set by the deadline engine on submitting, for a type its table has a period for
(task 4.11); otherwise empty.
"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, JsonValue, NonNegativeInt

from raindeer.db.repositories import DraftRepository
from raindeer.domain.claims import ResolvedSlot
from raindeer.domain.drafts import DraftFieldKind, DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import Locale
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import DraftStatus
from raindeer.queries._claims import ClaimView
from raindeer.queries._view import (
    DueDate,
    Sourced,
    UserAction,
    ViewContext,
    ViewModel,
    ViewNotFoundError,
    draft_actions,
    draft_next_statuses,
)

_DISCARDED = DraftStatus.DISCARDED


class DraftItem(ViewModel):
    id: UUID
    type: DraftType
    # The letter's language: the body and the choices' words are in it.
    language: Locale
    status: DraftStatus
    # Field name to text, the names the type's catalog spec gives (task 7.10).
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


class DraftFieldView(ViewModel):
    name: Identifier
    # None while the draft's type has no spec.
    kind: DraftFieldKind | None
    # The text as stored: the user's, a choice's code, or a drafted field's rendered claims.
    text: str | None
    # A `slot` field's value, resolved from the source object.
    value: ResolvedSlot | None
    # A `drafted` field's verified claims; empty once the user edited it.
    claims: list[ClaimView]
    # A drafted field the user changed: their text now, shown without citations.
    user_edited: bool


class DraftTextStatus(StrEnum):
    """The drafter's run for this draft (ADR-0025 amendment 2026-11-02): a worker job, so the
    view says when it is still writing."""

    # Never requested, or the type has no drafted field.
    NONE = "none"
    PREPARING = "preparing"
    READY = "ready"
    # The run broke or every claim failed; it may be requested again.
    FAILED = "failed"


class DraftDetail(DraftItem):
    # The catalog spec version the fields follow; None while the type has no spec.
    spec_version: NonNegativeInt | None
    # In the spec's order; by name while the type has no spec.
    field_details: list[DraftFieldView]
    # Claims the verifier removed from the drafted fields (ADR-0024).
    removed_claims: NonNegativeInt
    text_status: DraftTextStatus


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
        language=draft.language,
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
    """Most recently changed first; discarded drafts are left out (task 7.7)."""
    drafts = [d for d in await ctx.repo(DraftRepository).list() if d.status is not _DISCARDED]
    drafts.sort(key=lambda draft: (draft.updated_at, draft.id), reverse=True)
    return DraftsView(drafts=[draft_item(ctx, draft) for draft in drafts])


async def load_draft(ctx: ViewContext, draft_id: UUID) -> DraftDetail:
    draft = await ctx.repo(DraftRepository).get(draft_id)
    # A discarded draft is gone from the views; the export still holds it.
    if draft is None or draft.status is _DISCARDED:
        raise ViewNotFoundError(f"no draft {draft_id} for this user")
    item = draft_item(ctx, draft)
    details = [
        DraftFieldView(name=name, kind=None, text=text, value=None, claims=[], user_edited=False)
        for name, text in sorted(item.fields.items())
    ]
    return DraftDetail(
        **item.model_dump(),
        spec_version=None,
        field_details=details,
        removed_claims=0,
        # The drafter's status is stored from task 7.14.
        text_status=DraftTextStatus.NONE,
    )
