"""dismiss_document: the user takes a failed document off Now (user only, task 13.1).

Sets `documents.attention_dismissed_at`; the document stays on Documents with its retry, and
`retry_document` clears the mark. The status, the failure reason and the lifecycle are untouched,
and the mark is not part of the domain `Document`. A repeat keeps the first time.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.commands._intake import document_ref, load_document
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DocumentStatus

_NAME = "dismiss_document"


class DismissDocument(CommandInput):
    document_id: UUID


@command(_NAME, input=DismissDocument, actors={ActorKind.USER})
async def dismiss_document(ctx: CommandContext, input: DismissDocument) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    document = await load_document(ctx, input.document_id)
    if document.status is not DocumentStatus.FAILED:
        raise InvalidInputError(_NAME, [{"loc": ["document_id"], "type": "not_failed"}])
    repository = DocumentRepository(ctx.session, ctx.cipher)
    if document.id not in await repository.attention_dismissed():
        await repository.set_attention_dismissed(document.id, ctx.now)
    return [document_ref(document)]
