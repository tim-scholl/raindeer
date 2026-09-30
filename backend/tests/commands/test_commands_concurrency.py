"""Concurrent identical requests produce one event (ADR-0008). These tests commit for real.

A barrier holds both requests after their idempotency lookup, so both really race to insert;
without it the second request would usually just find the first one's event.
"""

import asyncio
import dataclasses
from collections.abc import Sequence
from typing import Any

from command_support import (
    TEST_PROVIDER,
    Committed,
    fake_registry,
    read_events,
    read_facts,
    read_findings,
    register,
)

from raindeer.commands import registry
from raindeer.commands._framework import (
    Actor,
    CommandContext,
    CommandResult,
    CommandServices,
    Registry,
    dispatch,
)
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FactStatus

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
