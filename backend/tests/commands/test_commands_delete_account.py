"""delete_account: everything the user owns goes, the key too; a tombstone stays (ADR-0009).

Every table is covered by tests/db/test_db_user_tables.py; these tests check the command itself.
"""

from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_events,
    read_user,
    register,
    seed_deadline,
    seed_draft,
    seed_fact,
    seed_proposal,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import UserStatus


async def _delete(
    services: CommandServices,
    user_id: UUID,
    input: object = None,
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        "delete_account",
        {"confirm": True} if input is None else input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


async def _seeded_user(services: CommandServices) -> UUID:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    await seed_proposal(services, user_id, fact.id)
    await seed_deadline(services, user_id)
    await seed_draft(services, user_id)
    await dispatch(
        services,
        "update_preferences",
        {"locale": "en"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    return user_id


async def test_leaves_a_tombstone(services: CommandServices) -> None:
    user_id = await _seeded_user(services)

    result = await _delete(services, user_id)

    user = await read_user(services, user_id)
    assert user is not None
    assert user.status is UserStatus.DELETED
    assert (user.keycloak_sub, user.locale, user.plain_language) == (None, None, None)
    assert user.deleted_at == NOW
    assert user.updated_at == NOW
    # The register_user event is gone; the tombstone doesn't point at its deletion event.
    assert user.origin_event_id is None
    assert result.objects == (
        ResultRef(type=ObjectType.USER, id=user_id, status=UserStatus.DELETED.value),
    )


async def test_writes_one_event_without_payload_hash(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    key = new_id()

    result = await _delete(services, user_id, key=key)

    (event,) = await read_events(services, user_id)
    assert event.id == result.event_id
    assert (event.command, event.actor_kind, event.actor_id) == (
        "delete_account",
        ActorKind.USER,
        str(user_id),
    )
    assert event.payload_hash is None
    assert event.idempotency_key == key
    assert event.result == result.objects


async def test_destroys_the_key(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    await _delete(services, user_id)
    async with services.session_factory() as session:
        assert await UserKeyRepository(session).get(user_id) is None


async def test_another_users_case_file_stays(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    other_id = await _seeded_user(services)
    before = await read_events(services, other_id)

    await _delete(services, user_id)

    assert await read_events(services, other_id) == before
    other = await read_user(services, other_id)
    assert other is not None and other.status is UserStatus.ACTIVE
    async with services.session_factory() as session:
        assert await UserKeyRepository(session).get(other_id) is not None


@pytest.mark.parametrize(
    "input", [{}, {"confirm": False}, {"confirm": "yes"}, {"confirm": True, "reason": "x"}]
)
async def test_needs_an_explicit_confirmation(services: CommandServices, input: object) -> None:
    user_id = await _seeded_user(services)
    events = await read_events(services, user_id)

    with pytest.raises(InvalidInputError):
        await _delete(services, user_id, input)

    assert await read_events(services, user_id) == events
    user = await read_user(services, user_id)
    assert user is not None and user.status is UserStatus.ACTIVE


@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.system("test_job")])
async def test_only_the_user_deletes_the_account(services: CommandServices, actor: Actor) -> None:
    user_id = await _seeded_user(services)
    with pytest.raises(ActorNotPermittedError):
        await _delete(services, user_id, actor=actor)
    user = await read_user(services, user_id)
    assert user is not None and user.status is UserStatus.ACTIVE


async def test_replay_returns_the_stored_result(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    key = new_id()
    first = await _delete(services, user_id, key=key)

    again = await _delete(services, user_id, key=key)

    assert again == first.evolve(replayed=True)
    assert len(await read_events(services, user_id)) == 1


async def test_another_key_after_deletion_is_not_found(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    await _delete(services, user_id)
    with pytest.raises(ObjectNotFoundError):
        await _delete(services, user_id)
    assert len(await read_events(services, user_id)) == 1


async def test_unknown_user(services: CommandServices) -> None:
    with pytest.raises(ObjectNotFoundError):
        await _delete(services, new_id())


async def test_no_command_runs_for_a_deleted_user(services: CommandServices) -> None:
    user_id = await _seeded_user(services)
    await _delete(services, user_id)
    with pytest.raises(ObjectNotFoundError):
        await dispatch(
            services,
            "create_draft",
            {"type": "data_request"},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert len(await read_events(services, user_id)) == 1


async def test_the_same_subject_registers_a_new_empty_user(services: CommandServices) -> None:
    sub = f"TEST-{new_id()}"
    user_id = await register(services, sub)
    await seed_fact(services, user_id)
    await _delete(services, user_id)

    new_user_id = await register(services, sub)

    assert new_user_id != user_id
    async with services.session_factory() as session:
        found = await UserRepository(session).get_by_keycloak_sub(sub)
    assert found is not None and found.id == new_user_id
    assert [event.command for event in await read_events(services, new_user_id)] == [
        "register_user"
    ]
