"""GET /v1/documents and /v1/documents/{id}: the user's documents, and what was read from one.

Storage key and checksum stay internal. Documents arrive with intake in phase 3; until then the
list is empty.
"""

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
