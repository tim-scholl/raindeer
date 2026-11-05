"""generate_draft_text: the drafter writes a draft's `drafted` fields as verified claims (user;
an agent's call runs directly, ADR-0025).

It marks the draft's text `preparing` and queues the drafter after commit (ADR-0025 amendment
2026-11-02); `record_draft_text` stores the outcome. Refused: a type without a spec or without a
drafted field, a draft without the source its spec requires (or whose decision left force), and
a submitted or discarded draft (409). A ready draft is being written again, so it returns to
`drafting`. While a run is `preparing` a request returns the draft; one asked for longer than
`REQUEUE_AFTER` ago has its job queued again, so a job lost with its worker runs after all. After a
`ready` or `failed` run the drafter runs again; its outcome replaces every drafted field, so an
agent's call is refused (`user_text`) while a drafted field holds the user's own text (review).
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._draft_text import REQUEUE_AFTER, drafted_fields, request_drafter
from raindeer.commands._drafts import draft_ref, load_draft, source_decision, source_problem
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE, DRAFT_TEXT_LIFECYCLE
from raindeer.domain.models import Draft
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus, DraftTextStatus
from raindeer.drafts.catalog import DraftSpec, draft_specs

_NAME = "generate_draft_text"


class GenerateDraftText(CommandInput):
    draft_id: UUID


def _holds_user_text(spec: DraftSpec, draft: Draft) -> bool:
    """A drafted field with text the drafter didn't store: the user wrote or edited it."""
    stored = set() if draft.drafted is None else set(draft.drafted.fields)
    return any(draft.fields.get(f.name) and f.name not in stored for f in drafted_fields(spec))


def _refused(loc: str, type: str) -> InvalidInputError:
    return InvalidInputError(_NAME, [{"loc": [loc], "type": type}])


@command(
    _NAME,
    input=GenerateDraftText,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def generate_draft_text(ctx: CommandContext, input: GenerateDraftText) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    status = draft.status
    if status is not DraftStatus.DRAFTING:
        # From submitted on, the letter is what the user sent; the lifecycle refuses (409).
        status = DRAFT_LIFECYCLE.transition(status, DraftStatus.DRAFTING)
    spec = draft_specs().get(draft.type)
    if spec is None:
        raise _refused("draft_id", "no_spec")
    if not drafted_fields(spec):
        raise _refused("draft_id", "nothing_to_draft")
    decision = await source_decision(ctx, draft)
    source = None if draft.source_object is None else draft.source_object.type
    problem = source_problem(spec, source, decision)
    if problem is not None:
        raise InvalidInputError(_NAME, [problem])
    if ctx.actor.kind is ActorKind.AGENT and _holds_user_text(spec, draft):
        # The outcome replaces every drafted field; only the user may replace their own words.
        raise _refused("draft_id", "user_text")
    if draft.text_status is DraftTextStatus.PREPARING:
        assert draft.text_requested_at is not None
        if ctx.now - draft.text_requested_at < REQUEUE_AFTER:
            return [draft_ref(draft)]
        # Queued again from now, so requests right after this one don't queue more jobs.
        requeued = draft.evolve(text_requested_at=ctx.now, updated_at=touched_at(ctx, draft))
        await DraftRepository(ctx.session, ctx.cipher).update(requeued)
        request_drafter(ctx, draft.id)
        return [draft_ref(requeued)]
    asked = draft.evolve(
        status=status,
        text_status=DRAFT_TEXT_LIFECYCLE.transition(draft.text_status, DraftTextStatus.PREPARING),
        text_requested_at=ctx.now,
        text_failure_reason=None,
        updated_at=touched_at(ctx, draft),
    )
    await DraftRepository(ctx.session, ctx.cipher).update(asked)
    request_drafter(ctx, draft.id)
    return [draft_ref(asked)]
