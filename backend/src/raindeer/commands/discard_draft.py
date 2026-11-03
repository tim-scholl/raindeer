"""discard_draft: a draft in `drafting` or `ready` becomes `discarded` (user; an agent proposes,
ADR-0025).

An agent's call runs directly only for a draft an agent created in the same chat thread, so an
agent can undo its own draft; otherwise it records a proposal the user accepts, so the handler
deals with proposals itself. The thread is found from the two calls' correlation ids: a chat
turn's commands and messages all carry the turn's (ADR-0025 amendment 2026-11-03). Discarding
closes the open proposals to discard the draft, as accepted.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._drafts import draft_ref, load_draft
from raindeer.commands._findings import finding_ref, resolve_finding
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    command,
    open_proposals,
    record_proposal,
)
from raindeer.db.repositories import ChatMessageRepository, DraftRepository, EventRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DraftStatus, FindingStatus

DISCARD_DRAFT = "discard_draft"
CREATE_DRAFT = "create_draft"


class DiscardDraft(CommandInput):
    draft_id: UUID


@command(
    DISCARD_DRAFT,
    input=DiscardDraft,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def discard_draft(ctx: CommandContext, input: DiscardDraft) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    # Checked for an agent too, so the inbox never gets a proposal that can't be carried out.
    status = DRAFT_LIFECYCLE.transition(draft.status, DraftStatus.DISCARDED)
    if ctx.proposing:
        if not await _created_in_this_thread(ctx, draft):
            about = ObjectRef(type=ObjectType.DRAFT, id=draft.id)
            return [await record_proposal(ctx, DISCARD_DRAFT, input, related=[about])]
        ctx.act_directly()
    changed = draft.evolve(status=status, updated_at=touched_at(ctx, draft))
    await DraftRepository(ctx.session, ctx.cipher).update(changed)
    return [draft_ref(changed), *await _close_proposals(ctx, draft)]


async def _created_in_this_thread(ctx: CommandContext, draft: Draft) -> bool:
    """Whether an agent created `draft` in the chat thread this call belongs to."""
    created = await EventRepository(ctx.session, ctx.user_id).get(draft.origin_event_id)
    if (
        created is None
        or created.command != CREATE_DRAFT
        or created.actor_kind is not ActorKind.AGENT
    ):
        return False
    chats = ChatMessageRepository(ctx.session, ctx.cipher)
    thread_id = await chats.thread_of(ctx.correlation_id)
    return thread_id is not None and thread_id == await chats.thread_of(created.correlation_id)


async def _close_proposals(ctx: CommandContext, draft: Draft) -> list[ResultRef]:
    """What the open proposals to discard this draft asked for has happened: accepted."""
    refs = []
    for finding, proposal in await open_proposals(ctx, DISCARD_DRAFT):
        if proposal.input.get("draft_id") == str(draft.id):
            refs.append(finding_ref(await resolve_finding(ctx, finding, FindingStatus.ACCEPTED)))
    return refs
