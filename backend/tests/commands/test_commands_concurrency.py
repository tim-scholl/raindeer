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
    TEST_PROVIDER,
    Committed,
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
)
from sqlalchemy import text

from raindeer.commands import registry
from raindeer.commands._framework import (
    Actor,
    CommandContext,
    CommandResult,
    CommandServices,
    Registry,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.findings import AgentProposalPayload
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus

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
