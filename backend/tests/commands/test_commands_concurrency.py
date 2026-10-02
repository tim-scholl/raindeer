"""Concurrent identical requests produce one event (ADR-0008). These tests commit for real.

A barrier holds both requests after their idempotency lookup, so both really race to insert;
without it the second request would usually just find the first one's event.
"""

import asyncio
import dataclasses
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    EFFECTS,
    NOW,
    TEST_PROVIDER,
    Committed,
    Note,
    _add_note,
    fake_registry,
    read_drafts,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_deadline,
    seed_draft,
    seed_fact,
    seed_finding,
    seed_proposal,
    user_key,
)
from sqlalchemy import text

from raindeer.commands import registry
from raindeer.commands._framework import (
    Actor,
    AgentMode,
    CommandContext,
    CommandResult,
    CommandServices,
    CommandSpec,
    IdempotencyConflictError,
    ObjectNotFoundError,
    Registry,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands._framework.locks import lock_user
from raindeer.db.repositories import FindingRepository, UserKeyRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FactStatus, FindingStatus
from raindeer.queries._view import open_view
from raindeer.queries.export import ExportBundle, load_export
from raindeer.security.crypto import FieldCipher

TIMEOUT = 10


def _with_barrier_in_handler(name: str, source: Registry) -> tuple[Registry, asyncio.Barrier]:
    barrier = asyncio.Barrier(2)
    spec = source.get(name)
    inner = spec.handler

    async def handler(ctx: CommandContext, input: Any) -> Sequence[ResultRef]:
        await barrier.wait()
        return await inner(ctx, input)

    racing = Registry()
    racing.add(dataclasses.replace(spec, handler=handler))
    return racing, barrier


async def _twice(services: CommandServices, name: str, input: dict[str, Any], **kwargs: Any):
    async with asyncio.timeout(TIMEOUT):
        return await asyncio.gather(
            dispatch(services, name, input, **kwargs),
            dispatch(services, name, input, **kwargs),
        )


def _one_replayed(results: Sequence[CommandResult]) -> None:
    assert sorted(r.replayed for r in results) == [False, True]
    assert results[0].event_id == results[1].event_id
    assert results[0].objects == results[1].objects


async def test_concurrent_identical_commands_write_one_event(committed: Committed) -> None:
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    racing, _ = _with_barrier_in_handler("note", fake_registry)

    results = await _twice(
        dataclasses.replace(services, registry=racing),
        "note",
        {"text": "race"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    _one_replayed(results)
    assert [e.command for e in await read_events(services, user_id)] == ["register_user", "note"]
    assert len(await read_findings(services, user_id)) == 1


async def test_concurrent_update_preferences_write_one_event(committed: Committed) -> None:
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    racing, _ = _with_barrier_in_handler("update_preferences", registry)

    results = await _twice(
        dataclasses.replace(services, registry=racing),
        "update_preferences",
        {"locale": "sv"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    _one_replayed(results)
    commands = [e.command for e in await read_events(services, user_id)]
    assert commands == ["register_user", "update_preferences"]


async def test_concurrent_registrations_of_one_subject_create_one_user(
    committed: Committed,
) -> None:
    services = committed.services
    sub = f"TEST-{new_id()}"
    committed.keycloak_subs.append(sub)
    barrier = asyncio.Barrier(2)
    spec = registry.get("register_user")
    assert spec.existing_user is not None
    lookup = spec.existing_user
    calls = 0

    async def existing_user(session: Any, input: Any) -> Any:
        nonlocal calls
        found = await lookup(session, input)
        calls += 1
        # Both first lookups wait for each other; the retry after the conflict doesn't.
        if calls <= 2:
            await barrier.wait()
        return found

    racing = Registry()
    racing.add(dataclasses.replace(spec, existing_user=existing_user))

    async with asyncio.timeout(TIMEOUT):
        results = await asyncio.gather(
            *(
                dispatch(
                    dataclasses.replace(services, registry=racing),
                    "register_user",
                    {"keycloak_sub": sub},
                    actor=Actor.system("test_setup"),
                    user_id=None,
                    idempotency_key=new_id(),
                )
                for _ in range(2)
            )
        )

    user_id = results[0].objects[0].id
    _one_replayed(results)
    async with services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(sub)
        wrapped = await UserKeyRepository(session).get(user_id)
    assert user is not None and user.id == user_id
    assert wrapped is not None
    TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, user_id)
    assert len(await read_events(services, user_id)) == 1


async def test_concurrent_answers_leave_one_confirmed_fact(committed: Committed) -> None:
    # Two different requests, so neither is a replay: both handlers start before either writes.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    racing, _ = _with_barrier_in_handler("answer_onboarding", registry)

    def answer(cents: int) -> Any:
        value = {"type": "money", "value": {"cents": cents}}
        return dispatch(
            dataclasses.replace(services, registry=racing),
            "answer_onboarding",
            {"answers": [{"key": "housing.rent_monthly", "value": value}]},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )

    async with asyncio.timeout(TIMEOUT):
        await asyncio.gather(answer(78_000), answer(80_000))

    earlier, current = await read_facts(services, user_id)
    assert (earlier.status, current.status) == (FactStatus.SUPERSEDED, FactStatus.CONFIRMED)
    assert current.supersedes_id == earlier.id
    assert len(await read_events(services, user_id)) == 3


def _held_at_the_start(keys: set[UUID]) -> Registry:
    """The real commands, with the requests that carry `keys` starting their handlers together.

    Follow-up commands run under a derived key, so they aren't held.
    """
    barrier = asyncio.Barrier(len(keys))

    def held(inner: Any) -> Any:
        async def handler(ctx: CommandContext, input: Any) -> Sequence[ResultRef]:
            if ctx.idempotency_key in keys:
                await barrier.wait()
            return await inner(ctx, input)

        return handler

    racing = Registry()
    for spec in registry:
        racing.add(dataclasses.replace(spec, handler=held(spec.handler)))
    return racing


async def _proposed_fact(services: CommandServices, user_id: UUID) -> tuple[dict[str, Any], UUID]:
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)
    return {"fact_id": str(fact.id)}, proposal.id


async def _proposed_deadline(
    services: CommandServices, user_id: UUID
) -> tuple[dict[str, Any], UUID]:
    deadline = await seed_deadline(services, user_id)
    input: dict[str, Any] = {"deadline_id": str(deadline.id)}
    proposal = await seed_finding(
        services,
        user_id,
        AgentProposalPayload(agent="test_agent", command="track_deadline", input=input),
        related=[ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)],
    )
    return input, proposal.id


@pytest.mark.parametrize(
    ("command", "seed", "resolved"),
    [
        ("confirm_fact", _proposed_fact, (ObjectType.FACT, "confirmed")),
        ("track_deadline", _proposed_deadline, (ObjectType.DEADLINE, "tracked")),
    ],
)
async def test_accepting_a_proposal_while_resolving_its_object_applies_it_once(
    committed: Committed, command: str, seed: Any, resolved: tuple[ObjectType, str]
) -> None:
    # One request goes from the finding to the object, the other from the object to the
    # finding. Both take the user lock first, so they run one after the other instead of
    # deadlocking.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    input, proposal_id = await seed(services, user_id)
    accept_key, direct_key = new_id(), new_id()
    racing = dataclasses.replace(services, registry=_held_at_the_start({accept_key, direct_key}))

    def run(name: str, input: dict[str, Any], key: UUID) -> Any:
        return dispatch(
            racing, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=key
        )

    async with asyncio.timeout(TIMEOUT):
        outcomes = await asyncio.gather(
            run("accept_finding", {"finding_id": str(proposal_id)}, accept_key),
            run(command, input, direct_key),
            return_exceptions=True,
        )

    # The second one finds its object already resolved by the first.
    refused = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
    assert [type(error) for error in refused] == [TransitionNotAllowedError]
    (applied,) = [outcome for outcome in outcomes if isinstance(outcome, CommandResult)]
    assert {(ref.type, ref.status) for ref in applied.objects} == {
        (ObjectType.FINDING, "accepted"),
        resolved,
    }
    (finding,) = await read_findings(services, user_id)
    assert finding.status is FindingStatus.ACCEPTED
    commands = [event.command for event in await read_events(services, user_id)][1:]
    assert commands in (["accept_finding", command], [command])


async def test_concurrent_edits_of_one_draft_both_land(committed: Committed) -> None:
    # Two different requests fill different fields. Both handlers start before either writes,
    # and neither merge may drop what the other one stored.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    draft = await seed_draft(services, user_id)
    keys = {"reason": new_id(), "period": new_id()}
    racing = dataclasses.replace(services, registry=_held_at_the_start(set(keys.values())))

    def edit(name: str) -> Any:
        return dispatch(
            racing,
            "update_draft_fields",
            {"draft_id": str(draft.id), "fields": {name: f"TEST {name}"}},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=keys[name],
        )

    async with asyncio.timeout(TIMEOUT):
        await asyncio.gather(edit("reason"), edit("period"))

    (stored,) = await read_drafts(services, user_id)
    assert stored.fields == {"reason": "TEST reason", "period": "TEST period"}
    assert len(await read_events(services, user_id)) == 3


async def _waits_for(
    services: CommandServices, lock: str, params: dict[str, Any], run: Any
) -> None:
    """`run()` doesn't finish while another transaction holds `lock`, and does once it's gone."""
    async with services.session_factory() as holder, holder.begin():
        await holder.execute(text(lock), params)
        task = asyncio.create_task(run())
        done, _ = await asyncio.wait({task}, timeout=0.5)
        assert not done, "the command didn't wait for the lock"
    async with asyncio.timeout(TIMEOUT):
        await task


async def _draft_command(committed: Committed, command: str) -> tuple[UUID, UUID, Any]:
    """A user, the draft the command works on, and a call of the command."""
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    draft = await seed_draft(services, user_id)
    inputs = {
        "create_draft": {"type": "data_request"},
        "update_draft_fields": {"draft_id": str(draft.id), "fields": {"reason": "TEST text"}},
        "advance_draft_status": {"draft_id": str(draft.id), "status": "ready"},
    }

    def run() -> Any:
        return dispatch(
            services,
            command,
            inputs[command],
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )

    return user_id, draft.id, run


@pytest.mark.parametrize("command", ["create_draft", "update_draft_fields", "advance_draft_status"])
async def test_draft_commands_take_the_user_lock(committed: Committed, command: str) -> None:
    # The same mode the commands take: inserts that reference the user (KEY SHARE) don't wait
    # for it, so only the command's own lock can make it wait.
    user_id, _, run = await _draft_command(committed, command)
    lock = "SELECT id FROM users WHERE id = :id FOR NO KEY UPDATE"
    await _waits_for(committed.services, lock, {"id": user_id}, run)


@pytest.mark.parametrize("command", ["update_draft_fields", "advance_draft_status"])
async def test_draft_commands_lock_the_draft(committed: Committed, command: str) -> None:
    # KEY SHARE conflicts with the command's FOR UPDATE but not with its UPDATE, which changes
    # no key column: only loading the draft for update makes the command wait.
    _, draft_id, run = await _draft_command(committed, command)
    lock = "SELECT id FROM drafts WHERE id = :id FOR KEY SHARE"
    await _waits_for(committed.services, lock, {"id": draft_id}, run)


# Every command a user or an agent can call, with what it needs seeded. A new command fails
# `test_every_command_path_takes_the_user_lock` until it is listed here.
async def _command_input(services: CommandServices, user_id: UUID, name: str) -> dict[str, Any]:
    answers = {
        "answers": [
            {"key": "housing.rent_monthly", "value": {"type": "money", "value": {"cents": 1}}}
        ]
    }
    match name:
        case "accept_finding" | "dismiss_finding":
            fact = await seed_fact(services, user_id)
            return {"finding_id": str((await seed_proposal(services, user_id, fact.id)).id)}
        case "confirm_fact" | "dismiss_fact":
            return {"fact_id": str((await seed_fact(services, user_id)).id)}
        case "correct_fact":
            fact = await seed_fact(services, user_id)
            return {"fact_id": str(fact.id), "value": {"type": "money", "value": {"cents": 2}}}
        case "track_deadline" | "dismiss_deadline":
            return {"deadline_id": str((await seed_deadline(services, user_id)).id)}
        case "complete_deadline":
            deadline = await seed_deadline(services, user_id, DeadlineStatus.TRACKED)
            return {"deadline_id": str(deadline.id)}
        case "create_draft":
            return {"type": "data_request"}
        case "update_draft_fields":
            draft = await seed_draft(services, user_id)
            return {"draft_id": str(draft.id), "fields": {"reason": "TEST text"}}
        case "advance_draft_status":
            return {"draft_id": str((await seed_draft(services, user_id)).id), "status": "ready"}
        case "answer_onboarding":
            return answers
        case "update_preferences":
            return {"locale": "en"}
        case "export_case_file":
            return {}
        case "delete_account":
            return {"confirm": True}
    raise AssertionError(f"no input for {name}: add it here")


_COMMAND_PATHS = [
    (spec.name, kind)
    for spec in registry
    for kind in sorted(spec.actors)
    if kind is not ActorKind.SYSTEM
]


@pytest.mark.parametrize(("command", "kind"), _COMMAND_PATHS)
async def test_every_command_path_takes_the_user_lock(
    committed: Committed, command: str, kind: ActorKind
) -> None:
    # Also an agent's proposal: without the lock it could write after delete_account.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    input = await _command_input(services, user_id, command)
    actor = Actor.user(user_id) if kind is ActorKind.USER else Actor.agent("test_agent")

    def run() -> Any:
        return dispatch(
            services, command, input, actor=actor, user_id=user_id, idempotency_key=new_id()
        )

    lock = "SELECT id FROM users WHERE id = :id FOR NO KEY UPDATE"
    await _waits_for(services, lock, {"id": user_id}, run)


# An agent's proposal writes new rows, so only the user lock and its status check stop it:
# answer_onboarding adds a fact, the dispatcher's generic propose path (here the fake
# note_proposed) a finding.
_AGENT_PROPOSALS = [
    (
        "answer_onboarding",
        {
            "answers": [
                {"key": "housing.rent_monthly", "value": {"type": "money", "value": {"cents": 1}}}
            ]
        },
    ),
    ("note_proposed", {"text": "TEST note"}),
]


@pytest.mark.parametrize(("command", "input"), _AGENT_PROPOSALS)
async def test_a_proposal_waiting_for_a_deletion_writes_nothing(
    committed: Committed, command: str, input: dict[str, Any]
) -> None:
    # The agent's call loads the key before the deletion commits, then waits for the user
    # lock; once it gets it, the user is a tombstone and the call is refused.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    deleted, release = asyncio.Event(), asyncio.Event()
    deletion_spec = registry.get("delete_account")

    async def held_deletion(ctx: CommandContext, input: Any) -> Sequence[ResultRef]:
        refs = await deletion_spec.handler(ctx, input)
        deleted.set()
        await release.wait()
        return refs

    racing = Registry()
    for spec in registry:
        racing.add(
            dataclasses.replace(spec, handler=held_deletion) if spec is deletion_spec else spec
        )
    if command not in {spec.name for spec in registry}:
        racing.add(fake_registry.get(command))
    racing_services = dataclasses.replace(services, registry=racing)

    def run(name: str, input: dict[str, Any], actor: Actor) -> Any:
        return dispatch(
            racing_services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
        )

    async with asyncio.timeout(TIMEOUT):
        deletion = asyncio.create_task(
            run("delete_account", {"confirm": True}, Actor.user(user_id))
        )
        await deleted.wait()
        proposal = asyncio.create_task(run(command, input, Actor.agent("test_agent")))
        done, _ = await asyncio.wait({proposal}, timeout=0.5)
        assert not done, "the proposal didn't wait for the deletion"
        release.set()
        await deletion
        with pytest.raises(ObjectNotFoundError):
            await proposal

    assert [event.command for event in await read_events(services, user_id)] == ["delete_account"]
    async with services.session_factory() as session:
        for table in ("findings", "facts"):
            rows = await session.execute(
                text(f"SELECT count(*) FROM {table} WHERE user_id = :id"), {"id": user_id}
            )
            assert rows.scalar_one() == 0


async def test_the_export_read_waits_for_a_running_command(committed: Committed) -> None:
    # The bundle is read after the export command, outside its transaction: FOR SHARE on the
    # user makes it wait for a command that holds the user lock, so it never shows one half-way.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)

    async def read() -> ExportBundle:
        async with open_view(services, user_id) as ctx:
            return await load_export(ctx, exported_at=NOW)

    lock = "SELECT id FROM users WHERE id = :id FOR NO KEY UPDATE"
    await _waits_for(services, lock, {"id": user_id}, read)


async def test_deletion_waits_for_a_row_being_inserted(committed: Committed) -> None:
    # A transaction that inserted a row referencing the user holds FOR KEY SHARE on the user
    # until it ends. The deletion must wait for it and then delete that row too, not delete
    # around it and fail on (or leave) the row once it commits.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)

    async with services.session_factory() as holder, holder.begin():
        user = await UserRepository(holder).get(user_id)
        assert user is not None and user.origin_event_id is not None
        cipher = FieldCipher(await user_key(holder, user_id), user_id)
        payload = AgentProposalPayload(agent="test_agent", command="note", input={})
        await FindingRepository(holder, cipher).add(
            Finding(
                id=new_id(),
                user_id=user_id,
                origin_event_id=user.origin_event_id,
                created_at=NOW,
                updated_at=NOW,
                kind=payload.kind,
                severity=Severity.INFO,
                payload=payload,
                status=FindingStatus.NEW,
            )
        )
        deletion = asyncio.create_task(
            dispatch(
                services,
                "delete_account",
                {"confirm": True},
                actor=Actor.user(user_id),
                user_id=user_id,
                idempotency_key=new_id(),
            )
        )
        done, _ = await asyncio.wait({deletion}, timeout=0.5)
        assert not done, "the deletion didn't wait for the inserting transaction"
    async with asyncio.timeout(TIMEOUT):
        await deletion

    assert [event.command for event in await read_events(services, user_id)] == ["delete_account"]
    async with services.session_factory() as session:
        rows = await session.execute(
            text("SELECT count(*) FROM findings WHERE user_id = :id"), {"id": user_id}
        )
        assert rows.scalar_one() == 0


@pytest.mark.parametrize("command", [spec.name for spec in registry if spec.http_routable])
async def test_concurrent_duplicates_of_every_user_command_replay(
    committed: Committed, command: str
) -> None:
    # Both requests pass the key lookup before either writes. The second waits for the user
    # lock, then finds its object already changed (a transition: 409, a deleted user: 404) or
    # loses on the event's unique key; either way it must return the first one's result.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    input = await _command_input(services, user_id, command)
    # The whole registry, so a follow-up command (accept_finding's) is there too.
    held, _ = _with_barrier_in_handler(command, registry)
    racing = Registry()
    for spec in registry:
        racing.add(held.get(command) if spec.name == command else spec)

    results = await _twice(
        dataclasses.replace(services, registry=racing),
        command,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    _one_replayed(results)
    events = [event.command for event in await read_events(services, user_id)]
    assert events.count(command) == 1


async def test_a_duplicate_replayed_after_refusal_runs_no_effects(committed: Committed) -> None:
    # The refused attempt registered an after-commit effect before it was refused; it was
    # rolled back, so only the winner's effect may run.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    barrier = asyncio.Barrier(2)

    async def note_once(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
        await barrier.wait()
        await lock_user(ctx.session, ctx.user_id)

        async def effect() -> None:
            EFFECTS.append(input.text)

        ctx.after_commit(effect)
        if await FindingRepository(ctx.session, ctx.cipher).list():
            raise TransitionNotAllowedError("already noted")
        return [await _add_note(ctx, input.text)]

    racing = Registry()
    racing.add(
        CommandSpec(
            name="note_once",
            input=Note,
            handler=note_once,
            actors=frozenset({ActorKind.USER}),
            agent_mode=AgentMode.FORBIDDEN,
        )
    )

    results = await _twice(
        dataclasses.replace(services, registry=racing),
        "note_once",
        {"text": "once"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    _one_replayed(results)
    assert EFFECTS == ["once"]


async def test_a_racing_call_with_the_same_key_and_another_input_conflicts(
    committed: Committed,
) -> None:
    # The loser waits for the user lock, finds the fact already superseded, and the second
    # lookup finds the winner's event with another payload hash: a conflict, not a replay.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    fact = await seed_fact(services, user_id)
    held, _ = _with_barrier_in_handler("correct_fact", registry)
    racing = dataclasses.replace(services, registry=held)
    key = new_id()

    def correct(cents: int) -> Any:
        return dispatch(
            racing,
            "correct_fact",
            {"fact_id": str(fact.id), "value": {"type": "money", "value": {"cents": cents}}},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=key,
        )

    async with asyncio.timeout(TIMEOUT):
        outcomes = await asyncio.gather(correct(2), correct(3), return_exceptions=True)

    refused = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
    assert [type(error) for error in refused] == [IdempotencyConflictError]
    (applied,) = [outcome for outcome in outcomes if isinstance(outcome, CommandResult)]
    assert applied.replayed is False
    commands = [event.command for event in await read_events(services, user_id)]
    assert commands == ["register_user", "correct_fact"]
