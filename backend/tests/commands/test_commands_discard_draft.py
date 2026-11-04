"""discard_draft: a draft that hasn't been sent becomes `discarded` (ADR-0025, task 7.7).

The user discards any draft. An agent's call runs directly only for a draft an agent created in
the same chat thread, so an agent can undo its own draft; for any other draft it is a proposal.
A thread is found from the correlation ids of the two calls (ADR-0025 amendment 2026-11-03).
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_drafts,
    read_events,
    read_findings,
    register,
    seed_chat_turn,
    seed_draft,
)

from raindeer.commands._framework import (
    Actor,
    CommandResult,
    CommandServices,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
    recorded_proposal,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Draft, Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DraftStatus, FindingStatus

LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("chat")
SPEC_NAME = "discard_draft"
# The draft's status before, and after a discard; None where it is refused.
DISCARDS: list[tuple[DraftStatus, DraftStatus | None]] = [
    (DraftStatus.DRAFTING, DraftStatus.DISCARDED),
    (DraftStatus.READY, DraftStatus.DISCARDED),
    (DraftStatus.SUBMITTED, None),
    (DraftStatus.AWAITING, None),
    (DraftStatus.ANSWERED, None),
    (DraftStatus.DISCARDED, None),
]


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, Any],
    *,
    actor: Actor | None = None,
    correlation_id: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=correlation_id,
    )


async def _discard(
    services: CommandServices,
    user_id: UUID,
    draft_id: UUID,
    *,
    actor: Actor | None = None,
    correlation_id: UUID | None = None,
) -> CommandResult:
    return await _run(
        services,
        SPEC_NAME,
        user_id,
        {"draft_id": str(draft_id)},
        actor=actor,
        correlation_id=correlation_id,
    )


async def _created(
    services: CommandServices, user_id: UUID, actor: Actor, correlation_id: UUID
) -> Draft:
    """A draft from `create_draft`, called by `actor` in the turn of `correlation_id`."""
    result = await _run(
        services,
        "create_draft",
        user_id,
        {"type": "data_request"},
        actor=actor,
        correlation_id=correlation_id,
    )
    (ref,) = result.objects
    (draft,) = [d for d in await read_drafts(services, user_id) if d.id == ref.id]
    return draft


def _draft_ref(draft: Draft) -> ResultRef:
    return ResultRef(type=ObjectType.DRAFT, id=draft.id, status=draft.status.value)


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


def _proposed(services: CommandServices, result: CommandResult) -> bool:
    return recorded_proposal(services.registry.get(SPEC_NAME), result)


def _discarded(draft: Draft) -> Draft:
    return draft.evolve(status=DraftStatus.DISCARDED, updated_at=LATER)


# --- The user ---------------------------------------------------------------------------------


def test_the_table_covers_every_status() -> None:
    assert [before for before, _ in DISCARDS] == list(DraftStatus)


@pytest.mark.parametrize("by", ["user", "agent"])
@pytest.mark.parametrize(("before", "after"), DISCARDS)
async def test_discards(
    services: CommandServices, before: DraftStatus, after: DraftStatus | None, by: str
) -> None:
    # An agent's call is checked like the user's before anything is proposed.
    user_id = await register(services)
    draft = await seed_draft(services, user_id, before)
    services.clock.value = LATER  # type: ignore[attr-defined]
    actor = AGENT if by == "agent" else Actor.user(user_id)

    if after is None:
        with pytest.raises(TransitionNotAllowedError):
            await _discard(services, user_id, draft.id, actor=actor)
        assert await read_drafts(services, user_id) == [draft]
        assert await read_findings(services, user_id) == []
        assert [e.command for e in await read_events(services, user_id)] == ["register_user"]
        return

    result = await _discard(services, user_id, draft.id, actor=actor)

    if by == "agent":
        # The user created it: the agent only proposes.
        assert await read_drafts(services, user_id) == [draft]
        assert _proposed(services, result)
        return
    changed = _discarded(draft)
    assert await read_drafts(services, user_id) == [changed]
    assert result.objects == (_draft_ref(changed),)
    assert not _proposed(services, result)


@pytest.mark.parametrize("by", ["user", "agent"])
async def test_another_users_draft_is_not_found(services: CommandServices, by: str) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_draft(services, other_id)
    actor = AGENT if by == "agent" else Actor.user(user_id)

    for draft_id in (foreign.id, new_id()):
        with pytest.raises(ObjectNotFoundError):
            await _discard(services, user_id, draft_id, actor=actor)

    assert await read_drafts(services, other_id) == [foreign]
    assert await read_findings(services, user_id) == []


async def test_a_discarded_draft_cannot_be_edited(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, DraftStatus.DISCARDED)
    input = {"draft_id": str(draft.id), "fields": {"reply_format": "paper"}}
    with pytest.raises(TransitionNotAllowedError):
        await _run(services, "update_draft_fields", user_id, input, actor=AGENT)


# --- An agent's call ------------------------------------------------------------------------


async def test_an_agent_proposes_discarding_the_users_draft(services: CommandServices) -> None:
    user_id = await register(services)
    turn = new_id()
    await seed_chat_turn(services, user_id, new_id(), turn)
    # The user started it in that very thread: it is still the user's draft.
    draft = await _created(services, user_id, Actor.user(user_id), turn)

    result = await _discard(services, user_id, draft.id, actor=AGENT, correlation_id=turn)

    (finding,) = await read_findings(services, user_id)
    assert finding.kind is FindingKind.AGENT_PROPOSAL
    assert finding.payload == AgentProposalPayload(
        agent="chat", command=SPEC_NAME, input={"draft_id": str(draft.id)}
    )
    assert finding.related_objects == (ObjectRef(type=ObjectType.DRAFT, id=draft.id),)
    assert result.objects == (_finding_ref(finding),)
    assert _proposed(services, result)
    assert await read_drafts(services, user_id) == [draft]


@pytest.mark.parametrize("same_turn", [True, False])
async def test_an_agent_discards_a_draft_an_agent_created_in_the_thread(
    services: CommandServices, same_turn: bool
) -> None:
    user_id = await register(services)
    thread, created_in, discarded_in = new_id(), new_id(), new_id()
    await seed_chat_turn(services, user_id, thread, created_in)
    if same_turn:
        discarded_in = created_in
    else:
        await seed_chat_turn(services, user_id, thread, discarded_in)
    # Another agent of the thread may undo it too.
    draft = await _created(services, user_id, Actor.agent("drafter"), created_in)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _discard(services, user_id, draft.id, actor=AGENT, correlation_id=discarded_in)

    changed = _discarded(draft)
    assert await read_drafts(services, user_id) == [changed]
    assert result.objects == (_draft_ref(changed),)
    assert await read_findings(services, user_id) == []
    assert not _proposed(services, result)
    event = (await read_events(services, user_id))[-1]
    assert (event.command, event.actor_kind, event.actor_id) == (
        SPEC_NAME,
        ActorKind.AGENT,
        "chat",
    )


@pytest.mark.parametrize(
    "where", ["another_thread", "no_thread", "not_discarded_in_one", "turn_in_two_threads"]
)
async def test_an_agent_proposes_discarding_an_agents_draft_from_elsewhere(
    services: CommandServices, where: str
) -> None:
    user_id = await register(services)
    created_in, discarded_in = new_id(), new_id()
    if where == "another_thread":
        await seed_chat_turn(services, user_id, new_id(), created_in)
        await seed_chat_turn(services, user_id, new_id(), discarded_in)
    elif where == "no_thread":
        # A job's draft: no chat message carries its correlation id.
        discarded_in = created_in
    elif where == "turn_in_two_threads":
        # Never written that way (7.13); if it were, the thread is unknown: a proposal.
        thread = new_id()
        await seed_chat_turn(services, user_id, thread, created_in)
        await seed_chat_turn(services, user_id, new_id(), created_in)
        await seed_chat_turn(services, user_id, thread, discarded_in)
    else:
        await seed_chat_turn(services, user_id, new_id(), created_in)
    draft = await _created(services, user_id, AGENT, created_in)

    result = await _discard(services, user_id, draft.id, actor=AGENT, correlation_id=discarded_in)

    assert _proposed(services, result)
    assert await read_drafts(services, user_id) == [draft]


async def test_an_agent_proposes_discarding_a_draft_once(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id)

    first = await _discard(services, user_id, draft.id, actor=AGENT)
    second = await _discard(services, user_id, draft.id, actor=AGENT)

    assert first.objects == second.objects
    assert len(await read_findings(services, user_id)) == 1


async def test_accepting_the_proposal_discards_the_draft(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, DraftStatus.READY)
    proposed = await _discard(services, user_id, draft.id, actor=AGENT)
    (finding_ref,) = proposed.objects
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "accept_finding", user_id, {"finding_id": str(finding_ref.id)})

    changed = _discarded(draft)
    assert await read_drafts(services, user_id) == [changed]
    (finding,) = await read_findings(services, user_id)
    assert finding.status is FindingStatus.ACCEPTED
    # The finding once, accepted by the parent; then what discard_draft changed.
    assert result.objects == (_finding_ref(finding), _draft_ref(changed))


@pytest.mark.parametrize("by", ["user", "agent"])
async def test_discarding_closes_the_open_proposals_to_discard(
    services: CommandServices, by: str
) -> None:
    user_id = await register(services)
    thread, turn = new_id(), new_id()
    await seed_chat_turn(services, user_id, thread, turn)
    draft = await _created(services, user_id, AGENT, turn)
    other = await seed_draft(services, user_id)
    # Proposed from another thread, and one for another draft that stays open.
    elsewhere = await _discard(services, user_id, draft.id, actor=AGENT)
    kept = await _discard(services, user_id, other.id, actor=AGENT)
    services.clock.value = LATER  # type: ignore[attr-defined]

    actor = AGENT if by == "agent" else Actor.user(user_id)
    result = await _discard(services, user_id, draft.id, actor=actor, correlation_id=turn)

    findings = {f.id: f for f in await read_findings(services, user_id)}
    (closed_ref,) = elsewhere.objects
    closed = findings[closed_ref.id]
    # What it asked for happened, whoever did it.
    assert (closed.status, closed.updated_at) == (FindingStatus.ACCEPTED, LATER)
    assert findings[kept.objects[0].id].status is FindingStatus.NEW
    (stored,) = [d for d in await read_drafts(services, user_id) if d.id == draft.id]
    assert result.objects == (_draft_ref(stored), _finding_ref(closed))
    assert not _proposed(services, result)
