"""register_document: an uploaded file becomes a `received` document (user, system; ADR-0015).

The upload route has already checked the file, computed its keyed hash and stored it
encrypted under `document_id`. A file this user already uploaded returns the existing
document; the route then deletes the object it stored. That event's input then names a
`document_id` that was never created; its result names the existing document. A new document's
intake job is queued after commit (ADR-0015); an existing one's was queued when it was created.
"""

from collections.abc import Sequence
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._intake import request_intake
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import DocumentType, ReceivedVia
from raindeer.domain.models import Document, Sha256Hex
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import DocumentStatus
from raindeer.storage import document_key

# ADR-0015 upload limits; the route checks them on the file, the command on its input.
MAX_PAGES = 30
type DocumentMime = Literal["application/pdf", "image/jpeg", "image/png"]


class RegisterDocument(CommandInput):
    document_id: UUID
    # Keyed HMAC of the plaintext file (ADR-0015), never a plain SHA-256.
    sha256: Sha256Hex
    mime: DocumentMime
    pages: Annotated[int, Field(ge=1, le=MAX_PAGES)]


@command("register_document", input=RegisterDocument, actors={ActorKind.USER, ActorKind.SYSTEM})
async def register_document(ctx: CommandContext, input: RegisterDocument) -> Sequence[ResultRef]:
    # The lock orders concurrent uploads of one file, so the second finds the first's row
    # instead of failing on the unique hash; a deleted user is not found.
    await lock_case_file(ctx)
    documents = DocumentRepository(ctx.session, ctx.cipher)
    existing = await documents.get_by_sha256(input.sha256)
    if existing is not None:
        return [_ref(existing)]
    document = Document(
        id=input.document_id,
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        type=DocumentType.UNCLASSIFIED,
        status=DocumentStatus.RECEIVED,
        storage_key=document_key(ctx.user_id, input.document_id),
        sha256=input.sha256,
        mime=input.mime,
        pages=input.pages,
        received_via=ReceivedVia.UPLOAD,
        received_at=ctx.now,
    )
    await documents.add(document)
    request_intake(ctx, document.id)
    return [_ref(document)]


def _ref(document: Document) -> ResultRef:
    return ResultRef(type=ObjectType.DOCUMENT, id=document.id, status=document.status.value)
