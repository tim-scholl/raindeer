"""register_user: the user row plus a wrapped data key, idempotent per Keycloak subject."""

import pytest
from command_support import NOW, TEST_PROVIDER, read_events, read_user, register

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandServices,
    InvalidInputError,
    dispatch,
)
from raindeer.db.repositories import UserKeyRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import UserStatus


async def _register(
    services: CommandServices, input: dict[str, object], actor: Actor | None = None
):
    return await dispatch(
        services,
        "register_user",
        input,
        actor=actor or Actor.system("test_setup"),
        user_id=None,
        idempotency_key=new_id(),
    )


async def test_creates_the_user_with_default_preferences(services: CommandServices) -> None:
    sub = f"TEST-{new_id()}"
    result = await _register(services, {"keycloak_sub": sub})

    (ref,) = result.objects
    assert (ref.type, ref.status) == (ObjectType.USER, UserStatus.ACTIVE.value)
    user = await read_user(services, ref.id)
    assert user is not None
    assert user.keycloak_sub == sub
    assert (user.locale, user.plain_language) == (Locale.FI, False)
    # ADR-0019: email reminders are on until the user turns them off.
    assert user.email_reminders is True
    assert user.created_at == user.updated_at == NOW
    assert user.origin_event_id == result.event_id


async def test_takes_locale_and_plain_language(services: CommandServices) -> None:
    result = await _register(
        services, {"keycloak_sub": f"TEST-{new_id()}", "locale": "sv", "plain_language": True}
    )
    user = await read_user(services, result.objects[0].id)
    assert user is not None
    assert (user.locale, user.plain_language) == (Locale.SV, True)


async def test_writes_one_system_event_for_the_new_user(services: CommandServices) -> None:
    result = await _register(services, {"keycloak_sub": f"TEST-{new_id()}"})
    user_id = result.objects[0].id

    (event,) = await read_events(services, user_id)
    assert event.id == result.event_id
    assert (event.command, event.actor_kind, event.actor_id) == (
        "register_user",
        ActorKind.SYSTEM,
        "test_setup",
    )
    assert event.user_id == user_id
    assert event.payload_hash is not None


async def test_stores_a_data_key_wrapped_for_this_user(services: CommandServices) -> None:
    user_id = await register(services)
    async with services.session_factory() as session:
        wrapped = await UserKeyRepository(session).get(user_id)
    assert wrapped is not None
    TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, user_id)


async def test_each_user_gets_its_own_data_key(services: CommandServices) -> None:
    alice, bob = await register(services), await register(services)
    async with services.session_factory() as session:
        keys = [await UserKeyRepository(session).get(user_id) for user_id in (alice, bob)]
    assert keys[0] is not None and keys[1] is not None
    dek_a = TEST_PROVIDER.unwrap(keys[0].wrapped, keys[0].key_version, alice)
    dek_b = TEST_PROVIDER.unwrap(keys[1].wrapped, keys[1].key_version, bob)
    assert dek_a != dek_b


async def test_a_known_subject_replays_the_first_registration(services: CommandServices) -> None:
    sub = f"TEST-{new_id()}"
    first = await _register(services, {"keycloak_sub": sub})
    # Another idempotency key and other preferences: still the same user (ADR-0010).
    again = await _register(services, {"keycloak_sub": sub, "locale": "en"})

    assert again.replayed is True
    assert (again.event_id, again.objects) == (first.event_id, first.objects)
    assert len(await read_events(services, first.objects[0].id)) == 1
    user = await read_user(services, first.objects[0].id)
    assert user is not None and user.locale is Locale.FI


@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.user(new_id())])
async def test_only_the_system_registers_users(services: CommandServices, actor: Actor) -> None:
    with pytest.raises(ActorNotPermittedError):
        await _register(services, {"keycloak_sub": f"TEST-{new_id()}"}, actor)


@pytest.mark.parametrize(
    "input",
    [{}, {"keycloak_sub": ""}, {"keycloak_sub": "TEST-x", "locale": "de"}],
)
async def test_invalid_input(services: CommandServices, input: dict[str, object]) -> None:
    with pytest.raises(InvalidInputError):
        await _register(services, input)


async def test_refuses_a_user_id(services: CommandServices) -> None:
    with pytest.raises(ValueError, match="user_id"):
        await dispatch(
            services,
            "register_user",
            {"keycloak_sub": f"TEST-{new_id()}"},
            actor=Actor.system("test_setup"),
            user_id=new_id(),
            idempotency_key=new_id(),
        )
