"""retry_document: the user sends a failed document through intake again (user only, ADR-0015).

`failed` → `received`, the reason and the type cleared, and the intake job queued after commit.
A document only fails before anything was recorded from it, so there is nothing to undo. The
user's dismissal from Now (`dismiss_document`) is cleared, so a new failure shows again.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._intake import document_ref, load_document, request_intake
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import DocumentType
from raindeer.domain.lifecycles import DOCUMENT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DocumentStatus


class RetryDocument(CommandInput):
    document_id: UUID


@command("retry_document", input=RetryDocument, actors={ActorKind.USER})
async def retry_document(ctx: CommandContext, input: RetryDocument) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    document = await load_document(ctx, input.document_id)
    received = document.evolve(
        status=DOCUMENT_LIFECYCLE.transition(document.status, DocumentStatus.RECEIVED),
        failure_reason=None,
        # Classified again on the next run.
        type=DocumentType.UNCLASSIFIED,
        updated_at=touched_at(ctx, document),
    )
    repository = DocumentRepository(ctx.session, ctx.cipher)
    await repository.update(received)
    await repository.set_attention_dismissed(received.id, None)
    request_intake(ctx, received.id)
    return [document_ref(received)]
