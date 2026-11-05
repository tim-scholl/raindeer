"""What the drafter's commands share (task 7.14, ADR-0025 amendment 2026-11-02): the job, its
lock, the requeue time, and the letter text of drafted claims.

`generate_draft_text` queues `draft_text` after commit; the job runs the drafter and the verifier
and stores the outcome with `record_draft_text` as the system actor `drafter`.
"""

from collections.abc import Iterable
from datetime import timedelta
from typing import Final
from uuid import UUID

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import CitationRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import SectionCitation, ShownClaim
from raindeer.domain.drafts import DraftedText, DraftFieldKind
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.drafts.catalog import DraftSpec, FieldSpec
from raindeer.drafts.drafted import SectionLabel

DRAFT_TASK: Final = "raindeer.worker.draft_text"
# The system actor's name on the job's events.
DRAFT_JOB: Final = "drafter"
# Longer than a run with its retries takes: the draft call, up to 18 judge calls and about 30 s
# of retry waits. A younger `preparing` run is left to its job, which may be running.
REQUEUE_AFTER: Final = timedelta(minutes=10)


def drafter_lock(draft_id: UUID) -> str:
    """The queueing lock: one waiting job per draft."""
    return f"{DRAFT_TASK}:{draft_id}"


def request_drafter(ctx: CommandContext, draft_id: UUID) -> None:
    ctx.defer_after_commit(
        DRAFT_TASK,
        {"draft_id": str(draft_id), "user_id": str(ctx.user_id)},
        lock=drafter_lock(draft_id),
    )


def drafted_fields(spec: DraftSpec) -> tuple[FieldSpec, ...]:
    return tuple(f for f in spec.fields if f.kind is DraftFieldKind.DRAFTED)


def draft_owner(draft: Draft) -> ObjectRef:
    """What the draft's citations name as their owner."""
    return ObjectRef(type=ObjectType.DRAFT, id=draft.id)


def stored_citation_ids(claims: Iterable[ShownClaim]) -> set[UUID]:
    return {
        citation.citation_id
        for shown in claims
        for citation in shown.claim.citations
        if isinstance(citation, SectionCitation) and citation.citation_id is not None
    }


async def drop_drafted(
    ctx: CommandContext, draft: Draft, names: Iterable[str]
) -> DraftedText | None:
    """The draft's drafted text without the named fields, their citations deleted: the user's
    text now, or the drafter's to write again (ADR-0025)."""
    if draft.drafted is None:
        return None
    dropped = [draft.drafted.fields[n] for n in set(names) if n in draft.drafted.fields]
    ids = stored_citation_ids(claim for field in dropped for claim in field.claims)
    await CitationRepository(ctx.session, ctx.cipher).delete_owned(draft_owner(draft), ids)
    return draft.drafted.without(names)


async def section_labels(
    ctx: CommandContext, claims: Iterable[ShownClaim]
) -> dict[UUID, SectionLabel]:
    """How the letter names each section version the claims cite, from the corpus."""
    ids = {
        citation.section_version_id
        for shown in claims
        for citation in shown.claim.citations
        if isinstance(citation, SectionCitation)
    }
    located = await CorpusRepository(ctx.session).located(ids)
    return {id: SectionLabel(found.statute_id, found.label) for id, found in located.items()}
