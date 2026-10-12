"""GET /v1/documents, /v1/documents/{id} and its file: the user's documents, what was read
from one, and the original file.

Storage key and checksum stay internal. Documents arrive with intake in phase 3; until then the
list is empty.
"""

from dataclasses import dataclass
from uuid import UUID

from pydantic import AwareDatetime

from raindeer.db.repositories import DecisionRepository, DocumentRepository
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import DocumentType, ReceivedVia
from raindeer.domain.models import Document
from raindeer.domain.statuses import DecisionStatus, DocumentFailureReason, DocumentStatus
from raindeer.queries._items import (
    DecisionSummary,
    FactItem,
    decision_summary,
    fact_item,
    open_facts,
)
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError
from raindeer.storage import DocumentStore, ObjectNotFoundError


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


class DocumentsView(ViewModel):
    documents: list[DocumentItem]


class DocumentDetail(ViewModel):
    document: DocumentItem
    decisions: list[DecisionSummary]
    # Open facts read from this document.
    facts: list[FactItem]


def _document_item(document: Document) -> DocumentItem:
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
    )


async def load_documents(ctx: ViewContext) -> DocumentsView:
    """Most recently received first."""
    documents = await ctx.repo(DocumentRepository).list()
    documents.sort(key=lambda d: (d.received_at, d.id), reverse=True)
    return DocumentsView(documents=[_document_item(d) for d in documents])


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
        document=_document_item(document),
        decisions=[decision_summary(d) for d in decisions],
        facts=[fact_item(f) for f in facts],
    )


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
