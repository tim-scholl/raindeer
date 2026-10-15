"""What the document intake commands share (ADR-0015): the job they queue and the document lock.

`register_document` and `retry_document` queue `intake_document` after commit; the job then
moves the document on with the system commands `start_document_intake`, `fail_document` and
`record_extraction`.
"""

from uuid import UUID

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import DocumentRepository, NotFoundError
from raindeer.domain.models import Document
from raindeer.domain.refs import ObjectType, ResultRef

INTAKE_TASK = "raindeer.worker.intake_document"
# The system actor's name on the job's events.
INTAKE_JOB = "intake"


def intake_lock(document_id: UUID) -> str:
    """The queueing lock: one waiting intake job per document."""
    return f"{INTAKE_TASK}:{document_id}"


def request_intake(ctx: CommandContext, document_id: UUID) -> None:
    ctx.defer_after_commit(
        INTAKE_TASK,
        {"document_id": str(document_id), "user_id": str(ctx.user_id)},
        lock=intake_lock(document_id),
    )


async def load_document(ctx: CommandContext, document_id: UUID) -> Document:
    document = await DocumentRepository(ctx.session, ctx.cipher).get_for_update(document_id)
    if document is None:
        raise NotFoundError(f"no document {document_id} for this user")
    return document


def document_ref(document: Document) -> ResultRef:
    return ResultRef(type=ObjectType.DOCUMENT, id=document.id, status=document.status.value)
