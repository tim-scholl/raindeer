"""The dispatcher: one event per command, rollback on failure, idempotency, policies, proposals
and nested dispatch (ADR-0008). Uses the fake commands from `command_support`."""

import uuid
from uuid import UUID

import pytest
from command_support import (
    EFFECTS,
    NOW,
    SENTINEL,
    read_events,
    read_findings,
    read_user,
    register,
    user_key,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandServices,
    IdempotencyConflictError,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    UnknownCommandError,
    dispatch,
    recorded_proposal,
)
from raindeer.db.codec import canonical_json
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import FindingStatus
from raindeer.security.crypto import event_payload_hash

_AGENT = Actor.agent("test_agent")


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


def _actor(kind: ActorKind, user_id: UUID) -> Actor:
    if kind is ActorKind.USER:
        return Actor.user(user_id)
    if kind is ActorKind.AGENT:
        return Actor.agent("test_agent")
    return Actor.system("test_job")


async def _run(
    services: CommandServices,
    name: str,
    user_id: UUID,
    text: str = "hello",
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> tuple:
    result = await dispatch(
        services,
        name,
        {"text": text},
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )
    return result, await read_events(services, user_id)


@pytest.mark.parametrize("kind", list(ActorKind))
async def test_one_event_with_the_callers_actor(
    services: CommandServices, fake_services: CommandServices, kind: ActorKind
) -> None:
    user_id = await register(services)
    actor = _actor(kind, user_id)
    key = new_id()

    result, events = await _run(fake_services, "note", user_id, actor=actor, key=key)

    event = events[-1]
    assert [e.command for e in events] == ["register_user", "note"]
    assert (event.actor_kind, event.actor_id) == (kind, actor.id)
    assert event.id == result.event_id
    assert event.idempotency_key == key
    assert event.created_at == NOW
    assert event.result == result.objects
    assert result.replayed is False
    (ref,) = result.objects
    (finding,) = await read_findings(services, user_id)
    assert (ref.type, ref.id) == (ObjectType.FINDING, finding.id)
    assert finding.origin_event_id == event.id


async def test_user_actor_id_is_the_user_id(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    _, events = await _run(fake_services, "note", user_id)
    assert events[-1].actor_id == str(user_id)


async def test_user_actor_must_match_the_user(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(ValueError, match="actor"):
        await _run(fake_services, "note", user_id, actor=Actor.user(new_id()))


async def test_payload_hash_is_the_hmac_of_the_canonical_input(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    _, events = await _run(fake_services, "note", user_id, SENTINEL)

    async with services.session_factory() as session:
        dek = await user_key(session, user_id)
    expected = event_payload_hash(dek, canonical_json({"text": SENTINEL}))
    assert events[-1].payload_hash == expected
    assert SENTINEL.encode() not in events[-1].payload_hash


async def test_failing_handler_rolls_back_rows_and_event(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    before = await read_user(services, user_id)

    with pytest.raises(RuntimeError, match="handler failed"):
        await _run(fake_services, "explode", user_id)

    assert [e.command for e in await read_events(services, user_id)] == ["register_user"]
    assert await read_findings(services, user_id) == []
    assert await read_user(services, user_id) == before
    assert EFFECTS == []


async def test_after_commit_effects_run_once_after_commit(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "note", user_id, "first", key=key)
    await _run(fake_services, "note", user_id, "first", key=key)
    assert EFFECTS == ["first"]


async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    first, _ = await _run(fake_services, "note", user_id, key=key)

    again, events = await _run(fake_services, "note", user_id, key=key)

    assert again.replayed is True
    assert (again.event_id, again.objects) == (first.event_id, first.objects)
    assert [e.command for e in events] == ["register_user", "note"]
    assert len(await read_findings(services, user_id)) == 1


async def test_same_key_from_another_actor_kind_conflicts(
    services: CommandServices, fake_services: CommandServices
) -> None:
    """A user's replay of an agent's key must not return the agent's proposal as if applied."""
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "note_proposed", user_id, actor=Actor.agent("test_agent"), key=key)

    with pytest.raises(IdempotencyConflictError):
        await _run(fake_services, "note_proposed", user_id, key=key)
    assert len(await read_events(services, user_id)) == 2


async def test_same_key_with_another_body_conflicts(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "note", user_id, "one", key=key)

    with pytest.raises(IdempotencyConflictError):
        await _run(fake_services, "note", user_id, "two", key=key)
    assert len(await read_events(services, user_id)) == 2


async def test_same_key_for_another_command_is_a_new_command(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "note", user_id, key=key)
    result, events = await _run(fake_services, "note_user_only", user_id, key=key)
    assert result.replayed is False
    assert [e.command for e in events] == ["register_user", "note", "note_user_only"]


async def test_same_key_for_another_user_is_a_new_command(
    services: CommandServices, fake_services: CommandServices
) -> None:
    alice, bob = await register(services), await register(services)
    key = new_id()
    await _run(fake_services, "note", alice, key=key)
    result, _ = await _run(fake_services, "note", bob, key=key)
    assert result.replayed is False


async def test_agent_on_a_user_only_command_is_refused(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _run(fake_services, "note_user_only", user_id, actor=Actor.agent("test_agent"))
    assert len(await read_events(services, user_id)) == 1


@pytest.mark.parametrize("kind", [ActorKind.USER, ActorKind.AGENT])
async def test_only_the_system_calls_a_system_only_command(
    services: CommandServices, fake_services: CommandServices, kind: ActorKind
) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _run(fake_services, "note_system_only", user_id, actor=_actor(kind, user_id))
    result, _ = await _run(
        fake_services, "note_system_only", user_id, actor=Actor.system("test_job")
    )
    assert result.replayed is False


async def test_policy_is_checked_before_idempotency(
    services: CommandServices, fake_services: CommandServices
) -> None:
    """A stored result is never handed to an actor that may not call the command."""
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "note_user_only", user_id, key=key)
    with pytest.raises(ActorNotPermittedError):
        await _run(
            fake_services, "note_user_only", user_id, key=key, actor=Actor.agent("test_agent")
        )


async def test_unknown_command(fake_services: CommandServices) -> None:
    with pytest.raises(UnknownCommandError):
        await _run(fake_services, "no_such_command", new_id())


async def test_unknown_user_is_not_found(fake_services: CommandServices) -> None:
    with pytest.raises(ObjectNotFoundError):
        await _run(fake_services, "note", new_id(), actor=Actor.system("test_job"))


async def test_invalid_input_error_holds_no_input_values(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError) as caught:
        await dispatch(
            fake_services,
            "note",
            {"text": 12, "extra": SENTINEL},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    error = caught.value
    assert {tuple(e["loc"]) for e in error.errors} == {("text",), ("extra",)}
    assert SENTINEL not in repr(error.errors)
    assert SENTINEL not in str(error)
    assert "12" not in repr(error.errors)


async def test_repository_not_found_becomes_object_not_found(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(ObjectNotFoundError):
        await _run(fake_services, "missing", user_id)


async def test_refused_transition_becomes_a_conflict(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(TransitionNotAllowedError):
        await _run(fake_services, "bad_transition", user_id)


# --- Agent modes and proposals -------------------------------------------------------------


async def test_agent_in_direct_mode_runs_the_handler(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    await _run(fake_services, "note", user_id, "direct", actor=Actor.agent("test_agent"))
    (finding,) = await read_findings(services, user_id)
    assert isinstance(finding.payload, AgentProposalPayload)
    assert finding.payload.input == {"text": "direct"}


async def test_agent_in_propose_mode_records_a_proposal_instead(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    result, events = await _run(
        fake_services, "note_proposed", user_id, SENTINEL, actor=Actor.agent("test_agent")
    )

    (finding,) = await read_findings(services, user_id)
    assert finding.kind is FindingKind.AGENT_PROPOSAL
    assert finding.payload == AgentProposalPayload(
        agent="test_agent", command="note_proposed", input={"text": SENTINEL}
    )
    assert finding.origin_event_id == events[-1].id
    assert result.objects[0].id == finding.id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.AGENT, "test_agent")


async def test_user_in_propose_mode_runs_the_handler(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    await _run(fake_services, "note_proposed", user_id, "x")
    (finding,) = await read_findings(services, user_id)
    assert isinstance(finding.payload, AgentProposalPayload)
    assert finding.payload.input == {"text": "applied x"}


async def test_command_handling_its_own_proposals(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    result, _ = await _run(
        fake_services, "note_self_proposed", user_id, "x", actor=Actor.agent("test_agent")
    )
    findings = await read_findings(services, user_id)
    payloads = [f.payload for f in findings]
    assert AgentProposalPayload(agent="test_agent", command="note", input={"text": "x"}) in (
        payloads
    )
    assert len(result.objects) == 2


async def test_proposing_handler_that_records_no_proposal_fails(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(RuntimeError, match="proposal"):
        await _run(fake_services, "note_forgets_proposal", user_id, actor=Actor.agent("test_agent"))
    assert await read_findings(services, user_id) == []
    assert len(await read_events(services, user_id)) == 1


async def test_a_command_handling_its_proposals_may_act_directly(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    result, events = await _run(
        fake_services, "note_acts_directly", user_id, "own", actor=Actor.agent("test_agent")
    )
    assert result.objects == ()
    assert await read_findings(services, user_id) == []
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.AGENT, "test_agent")


@pytest.mark.parametrize("text", ["own+note", "own+proposal"])
async def test_acting_directly_leaves_nothing_in_the_inbox(
    services: CommandServices, fake_services: CommandServices, text: str
) -> None:
    # A direct run that also leaves a new finding would be told to the model as `proposed`.
    user_id = await register(services)
    with pytest.raises(RuntimeError):
        await _run(fake_services, "note_acts_directly", user_id, text, actor=_AGENT)
    assert await read_findings(services, user_id) == []
    assert len(await read_events(services, user_id)) == 1


async def test_a_proposal_left_out_of_the_result_fails(
    services: CommandServices, fake_services: CommandServices
) -> None:
    # The result is how an agent's tool knows it proposed (agents/tools.py).
    user_id = await register(services)
    with pytest.raises(RuntimeError, match="proposal"):
        await _run(fake_services, "note_hides_proposal", user_id, actor=_AGENT)
    assert await read_findings(services, user_id) == []


@pytest.mark.parametrize(
    ("command", "text", "proposed"),
    [
        ("note_proposed", "x", True),
        ("note_self_proposed", "x", True),
        ("note_acts_directly", "x", True),
        ("note_acts_directly", "own", False),
        # A direct command's result may list a new finding; it still wasn't proposed.
        ("note", "x", False),
    ],
)
async def test_the_result_says_whether_a_proposal_was_recorded(
    services: CommandServices,
    fake_services: CommandServices,
    command: str,
    text: str,
    proposed: bool,
) -> None:
    user_id = await register(services)
    key = new_id()
    result, _ = await _run(fake_services, command, user_id, text, actor=_AGENT, key=key)
    replayed, _ = await _run(fake_services, command, user_id, text, actor=_AGENT, key=key)

    spec = fake_services.registry.get(command)
    assert recorded_proposal(spec, result) is proposed
    assert recorded_proposal(spec, replayed) is proposed


# --- Dedupe of open proposals (ADR-0008 amendment 2026-11-03) ------------------------------


async def test_the_same_proposal_again_returns_the_open_one(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    first, _ = await _run(fake_services, "note_proposed", user_id, "x", actor=_AGENT)
    # Any agent: the inbox holds what is proposed, not who proposed it.
    second, events = await _run(
        fake_services, "note_proposed", user_id, "x", actor=Actor.agent("other_agent")
    )

    (finding,) = await read_findings(services, user_id)
    assert first.objects == second.objects == (_finding_ref(finding),)
    # The second call is still recorded, with the finding it was given.
    assert [e.command for e in events] == ["register_user", "note_proposed", "note_proposed"]
    assert events[-1].result == second.objects


async def test_another_input_is_another_proposal(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    await _run(fake_services, "note_proposed", user_id, "x", actor=_AGENT)
    await _run(fake_services, "note_proposed", user_id, "y", actor=_AGENT)
    await _run(fake_services, "note_self_proposed", user_id, "x", actor=_AGENT)

    proposals = [
        f.payload
        for f in await read_findings(services, user_id)
        if isinstance(f.payload, AgentProposalPayload) and f.payload.agent == "test_agent"
    ]
    commands = sorted((p.command, p.input["text"]) for p in proposals)
    assert commands == [("note", "x"), ("note_proposed", "x"), ("note_proposed", "y")]


async def test_a_dismissed_proposal_is_proposed_anew(
    services: CommandServices, fake_services: CommandServices
) -> None:
    # An accepted one too (test_commands_proposals.py): only the inbox counts.
    user_id = await register(services)
    first, _ = await _run(fake_services, "note_proposed", user_id, "x", actor=_AGENT)
    (ref,) = first.objects
    await dispatch(
        services,
        "dismiss_finding",
        {"finding_id": str(ref.id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    second, _ = await _run(fake_services, "note_proposed", user_id, "x", actor=_AGENT)

    assert second.objects[0].id != ref.id
    assert second.objects[0].status == FindingStatus.NEW.value


# --- Nested dispatch -----------------------------------------------------------------------


async def test_nested_dispatch_writes_its_own_event_in_the_same_transaction(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    result, events = await _run(fake_services, "parent", user_id, "x", key=key)

    # Event ids are taken when a command starts, so the parent's sorts first.
    parent_event, child_event = events[-2], events[-1]
    assert (parent_event.command, child_event.command) == ("parent", "note")
    assert child_event.correlation_id == parent_event.correlation_id
    assert (child_event.actor_kind, child_event.actor_id) == (ActorKind.USER, str(user_id))
    assert child_event.idempotency_key == uuid.uuid5(key, "note")
    assert parent_event.id == result.event_id
    assert len(result.objects) == 2
    assert EFFECTS == ["child x"]


async def test_replaying_the_parent_does_not_rerun_the_child(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    key = new_id()
    await _run(fake_services, "parent", user_id, "x", key=key)
    again, events = await _run(fake_services, "parent", user_id, "x", key=key)
    assert again.replayed is True
    assert [e.command for e in events] == ["register_user", "parent", "note"]


async def test_nested_dispatch_is_refused_for_agents(
    services: CommandServices, fake_services: CommandServices
) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _run(fake_services, "agent_parent", user_id, actor=Actor.agent("test_agent"))
    assert await read_findings(services, user_id) == []
