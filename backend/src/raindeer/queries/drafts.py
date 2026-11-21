"""GET /v1/drafts: every draft with its text, status steps and dates; GET /v1/drafts/{id}: one
draft with its fields as the catalog spec types them (task 7.14): a slot with its value from the
source decision, a drafted field with its verified claims, or as the user's text once they edited
it. A type without a spec shows its stored fields as untyped text.

`submitted_at` is when the user marked the draft submitted, not a confirmed delivery (task 1.8).
`reply_due` is set by the deadline engine on submitting, for a type its table has a period for
(task 4.11); otherwise empty.
"""

from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, JsonValue, NonNegativeInt

from raindeer.commands._explanations import explained_as_of
from raindeer.db.repositories import DecisionRepository, DraftRepository
from raindeer.domain.claims import ResolvedSlot
from raindeer.domain.drafts import DraftFieldKind, DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import DecisionField, Locale
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DraftStatus, DraftTextStatus
from raindeer.domain.values import DateValue
from raindeer.drafts.catalog import DraftSpec, FieldSpec, draft_specs
from raindeer.drafts.export import missing_characters
from raindeer.queries._claims import ClaimView, ClaimViews
from raindeer.queries._items import decision_provenance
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


class DraftDetail(DraftItem):
    # The catalog spec version the fields follow; None while the type has no spec.
    spec_version: NonNegativeInt | None
    # In the spec's order; by name while the type has no spec.
    field_details: list[DraftFieldView]
    # Claims the verifier removed from the drafted fields (ADR-0024).
    removed_claims: NonNegativeInt
    text_status: DraftTextStatus
    # Characters of the body the PDF's font can't show, each once; the DOCX shows them (9.7).
    pdf_missing_characters: list[str]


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
    # A discarded draft is gone from the views; the account's export bundle still holds it.
    if draft is None or draft.status is _DISCARDED:
        raise ViewNotFoundError(f"no draft {draft_id} for this user")
    item = draft_item(ctx, draft)
    spec = draft_specs().get(draft.type)
    if spec is None:
        details = [
            DraftFieldView(
                name=name, kind=None, text=text, value=None, claims=[], user_edited=False
            )
            for name, text in sorted(item.fields.items())
        ]
    else:
        details = await _typed_fields(ctx, spec, draft, item.fields)
    return DraftDetail(
        **item.model_dump(),
        spec_version=None if spec is None else spec.version,
        field_details=details,
        removed_claims=0 if draft.drafted is None else draft.drafted.removed_claims,
        text_status=draft.text_status,
        pdf_missing_characters=(
            missing_characters(draft.body, spec, draft.language) if draft.body else []
        ),
    )


async def load_draft_export(ctx: ViewContext, draft_id: UUID) -> Draft:
    """The draft GET /v1/drafts/{id}/export writes (task 7.15): one the views still show."""
    draft = await ctx.repo(DraftRepository).get(draft_id)
    if draft is None or draft.status is _DISCARDED:
        raise ViewNotFoundError(f"no draft {draft_id} for this user")
    return draft


async def _typed_fields(
    ctx: ViewContext, spec: DraftSpec, draft: Draft, texts: dict[str, str]
) -> list[DraftFieldView]:
    """The spec's fields in its order; a stored field the spec doesn't have is left out."""
    decision = await _source_decision(ctx, draft)
    drafted = {} if draft.drafted is None else draft.drafted.fields
    views = None
    if drafted and decision is not None and (as_of := explained_as_of(decision)) is not None:
        shown = [claim for field in drafted.values() for claim in field.claims]
        views = await ClaimViews.load(ctx.session, shown, as_of)
    details: list[DraftFieldView] = []
    for field in spec.fields:
        text = texts.get(field.name) or None
        stored = drafted.get(field.name)
        claims = [] if stored is None or views is None else [views.claim(c) for c in stored.claims]
        details.append(
            DraftFieldView(
                name=field.name,
                kind=field.kind,
                text=None if field.kind is DraftFieldKind.SLOT else text,
                value=_slot(field, decision),
                claims=claims,
                user_edited=(
                    field.kind is DraftFieldKind.DRAFTED and text is not None and stored is None
                ),
            )
        )
    return details


async def _source_decision(ctx: ViewContext, draft: Draft) -> Decision | None:
    source = draft.source_object
    if source is None or source.type is not ObjectType.DECISION:
        return None
    return await ctx.repo(DecisionRepository).get(source.id)


def _slot(field: FieldSpec, decision: Decision | None) -> ResolvedSlot | None:
    """A slot field's value from the source decision as it is now, as the body shows it."""
    if field.kind is not DraftFieldKind.SLOT or decision is None:
        return None
    # The only draft slot (`DRAFT_SLOTS`); the loader refuses any other.
    if field.slot != "decision.decision_date" or decision.decision_date is None:
        return None
    return ResolvedSlot(
        slot=field.slot,
        ref=decision.id,
        value=DateValue(value=decision.decision_date),
        provenance=decision_provenance(decision, DecisionField.DECISION_DATE),
    )
