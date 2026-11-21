"""GET /v1/documents, /v1/documents/{id} and its file: the user's documents, what was read
from one, and the original file.

Storage key and checksum stay internal. Documents arrive with intake in phase 3; until then the
list is empty.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final
from uuid import UUID

from pydantic import AwareDatetime

from raindeer.db.repositories import (
    DecisionRepository,
    DocumentRepository,
    ExtractionRepository,
)
from raindeer.domain.fact_keys import ProvenanceKind, fact_key
from raindeer.domain.kinds import DocumentType, ReceivedVia
from raindeer.domain.models import Document
from raindeer.domain.statuses import DecisionStatus, DocumentFailureReason, DocumentStatus
from raindeer.domain.values import FactValueType
from raindeer.intake.catalog import document_specs
from raindeer.intake.facts import plan_stored
from raindeer.queries._items import (
    DecisionSummary,
    FactItem,
    decision_summary,
    fact_item,
    open_facts,
)
from raindeer.queries._view import (
    UserAction,
    ViewContext,
    ViewModel,
    ViewNotFoundError,
    document_actions,
)
from raindeer.storage import DocumentStore, ObjectNotFoundError

# ADR-0015: a document `parsing` for longer is shown as delayed (derived, no status of its own).
DELAYED_AFTER: Final = timedelta(minutes=10)


class DocumentItem(ViewModel):
    id: UUID
    type: DocumentType
    status: DocumentStatus
    mime: str
    pages: int | None
    received_via: ReceivedVia
    received_at: AwareDatetime
    created_at: AwareDatetime
    # Why intake gave up; set exactly when the status is failed.
    failure_reason: DocumentFailureReason | None
    # Still `parsing` after `DELAYED_AFTER`: intake is waiting for the models (ADR-0015).
    delayed: bool
    actions: list[UserAction]


class DocumentsView(ViewModel):
    documents: list[DocumentItem]
    # Failed documents the user took off Now (`dismiss_document`, task 13.1). Beside the items,
    # not in them: `DocumentItem` is what the agents' `get_document` serves.
    attention_dismissed_ids: list[UUID]


class MissingValueItem(ViewModel):
    """A value the review asks for: `review_document` answers it by `key` and `field`."""

    key: str
    field: str
    # As the document gives it; when `validity_known` is false the user gives it (for a
    # monthly key, the month) and these are only a hint.
    valid_from: date | None
    valid_to: date | None
    validity_known: bool
    # The fact key's: the input to offer, and whether an unknown validity is a month.
    value_type: FactValueType
    periodic: bool


class DocumentDetail(ViewModel):
    document: DocumentItem
    decisions: list[DecisionSummary]
    # Open facts read from this document.
    facts: list[FactItem]
    # Values the extraction couldn't propose; only while the document awaits its review.
    missing_values: list[MissingValueItem]


def _document_item(ctx: ViewContext, document: Document) -> DocumentItem:
    return DocumentItem(
        id=document.id,
        type=document.type,
        status=document.status,
        mime=document.mime,
        pages=document.pages,
        received_via=document.received_via,
        received_at=document.received_at,
        created_at=document.created_at,
        failure_reason=document.failure_reason,
        # `updated_at` is when intake started it; a retried job doesn't change it.
        delayed=document.status is DocumentStatus.PARSING
        and ctx.now - document.updated_at > DELAYED_AFTER,
        actions=document_actions(document.status, document.failure_reason),
    )


async def load_documents(ctx: ViewContext) -> DocumentsView:
    """Most recently received first."""
    repository = ctx.repo(DocumentRepository)
    documents = await repository.list()
    documents.sort(key=lambda d: (d.received_at, d.id), reverse=True)
    dismissed = await repository.attention_dismissed()
    return DocumentsView(
        documents=[_document_item(ctx, d) for d in documents],
        attention_dismissed_ids=[d.id for d in documents if d.id in dismissed],
    )


async def load_document(ctx: ViewContext, document_id: UUID) -> DocumentDetail:
    document = await ctx.repo(DocumentRepository).get(document_id)
    if document is None:
        raise ViewNotFoundError(f"no document {document_id} for this user")
    # A dismissed decision is gone from the user's view; a proposed one awaits the review.
    decisions = [
        d
        for d in await ctx.repo(DecisionRepository).list()
        if d.document_id == document_id and d.status is not DecisionStatus.DISMISSED
    ]
    facts = [
        f
        for f in await open_facts(ctx)
        if f.source_type is ProvenanceKind.DOCUMENT and f.source_id == document_id
    ]
    return DocumentDetail(
        document=_document_item(ctx, document),
        decisions=[decision_summary(d) for d in decisions],
        facts=[fact_item(f) for f in facts],
        missing_values=await _missing_values(ctx, document),
    )


async def _missing_values(ctx: ViewContext, document: Document) -> list[MissingValueItem]:
    if document.status is not DocumentStatus.EXTRACTED:
        return []
    extraction = await ctx.repo(ExtractionRepository).latest_for_document(document.id)
    if extraction is None:
        return []
    return [
        MissingValueItem(
            key=slot.key,
            field=slot.field,
            valid_from=slot.valid_from,
            valid_to=slot.valid_to,
            validity_known=slot.validity_known,
            value_type=(spec := fact_key(slot.key)).value_type,
            periodic=spec.periodic,
        )
        for slot in plan_stored(extraction, document_specs()).missing
    ]


@dataclass(frozen=True, slots=True)
class DocumentFile:
    """A document's original file, decrypted. Sent as the file itself, never in a view model."""

    document_id: UUID
    mime: str
    data: bytes


async def load_document_file(
    ctx: ViewContext, store: DocumentStore, document_id: UUID
) -> DocumentFile:
    """Raises ViewNotFoundError for another user's document or a missing object, and the
    store's `StorageError` when it can't be reached."""
    document = await ctx.repo(DocumentRepository).get(document_id)
    if document is None:
        raise ViewNotFoundError(f"no document {document_id}")
    data = await read_document_file(ctx, store, document)
    if data is None:
        raise ViewNotFoundError(f"no stored file for document {document_id}")
    return DocumentFile(document_id=document.id, mime=document.mime, data=data)


async def read_document_file(
    ctx: ViewContext, store: DocumentStore, document: Document
) -> bytes | None:
    """The decrypted file, or None when its object is gone."""
    try:
        blob = await store.get(ctx.files.user_id, document.id)
    except ObjectNotFoundError:
        return None
    return ctx.files.decrypt(document.id, blob)
