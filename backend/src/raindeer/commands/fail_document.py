"""fail_document: intake gives up on a document, with a reason code (system only, ADR-0015).

Only from `parsing`: the lifecycle also allows `extracted` → `failed`, but a job that lost the race
to another one for the same document must not undo that one's extraction. The type is stored
when classification gave one (an employment services letter ends `unsupported_type`).
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._intake import document_ref, load_document
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import DocumentType
from raindeer.domain.lifecycles import DOCUMENT_LIFECYCLE, InvalidTransition
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DocumentFailureReason, DocumentStatus


class FailDocument(CommandInput):
    document_id: UUID
    reason: DocumentFailureReason
    document_type: DocumentType | None = None


@command("fail_document", input=FailDocument, actors={ActorKind.SYSTEM})
async def fail_document(ctx: CommandContext, input: FailDocument) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    document = await load_document(ctx, input.document_id)
    if document.status is not DocumentStatus.PARSING:
        raise InvalidTransition(DOCUMENT_LIFECYCLE.name, document.status, DocumentStatus.FAILED)
    failed = document.evolve(
        status=DOCUMENT_LIFECYCLE.transition(document.status, DocumentStatus.FAILED),
        failure_reason=input.reason,
        type=input.document_type or document.type,
        updated_at=touched_at(ctx, document),
    )
    await DocumentRepository(ctx.session, ctx.cipher).update(failed)
    return [document_ref(failed)]
