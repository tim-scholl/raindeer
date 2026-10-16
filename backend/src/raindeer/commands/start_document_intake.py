"""start_document_intake: the intake job takes a document (system only, ADR-0015).

`received` moves to `parsing`. A document already `parsing` stays so: the job is retried, or the
sweeper queued it again after a worker died, and the job carries on. Two jobs for one document
can't both finish it: `record_extraction` and `fail_document` take it only from `parsing`. Any
other status is refused, and the job ends without changes.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._intake import document_ref, load_document
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DOCUMENT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DocumentStatus


class StartDocumentIntake(CommandInput):
    document_id: UUID


@command("start_document_intake", input=StartDocumentIntake, actors={ActorKind.SYSTEM})
async def start_document_intake(
    ctx: CommandContext, input: StartDocumentIntake
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    document = await load_document(ctx, input.document_id)
    if document.status is DocumentStatus.PARSING:
        return [document_ref(document)]
    # Raises for anything but `received`.
    parsing = DOCUMENT_LIFECYCLE.transition(document.status, DocumentStatus.PARSING)
    started = document.evolve(status=parsing, updated_at=touched_at(ctx, document))
    await DocumentRepository(ctx.session, ctx.cipher).update(started)
    return [document_ref(started)]
