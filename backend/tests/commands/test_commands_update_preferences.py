"""update_preferences: locale, plain language and email reminders, user only."""

from datetime import timedelta
from uuid import UUID

import pytest
from command_support import NOW, read_events, read_user, register

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import UserStatus


async def _update(
    services: CommandServices, user_id: UUID, input: dict[str, object], actor: Actor | None = None
) -> CommandResult:
    return await dispatch(
        services,
        "update_preferences",
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def test_sets_locale_and_keeps_plain_language(services: CommandServices) -> None:
    user_id = await register(services)
    services.clock.value = NOW + timedelta(minutes=5)  # type: ignore[attr-defined]

    result = await _update(services, user_id, {"locale": "en"})

    user = await read_user(services, user_id)
    assert user is not None
    assert (user.locale, user.plain_language) == (Locale.EN, False)
    assert user.updated_at == NOW + timedelta(minutes=5)
    assert user.created_at == NOW
    assert result.objects == (
        ResultRef(type=ObjectType.USER, id=user_id, status=UserStatus.ACTIVE.value),
    )


async def test_sets_plain_language_and_keeps_locale(services: CommandServices) -> None:
    user_id = await register(services)
    await _update(services, user_id, {"plain_language": True})
    user = await read_user(services, user_id)
    assert user is not None
    assert (user.locale, user.plain_language) == (Locale.FI, True)


async def test_turns_email_reminders_off_and_on(services: CommandServices) -> None:
    user_id = await register(services)
    await _update(services, user_id, {"email_reminders": False})
    user = await read_user(services, user_id)
    assert user is not None
    assert (user.locale, user.plain_language, user.email_reminders) == (Locale.FI, False, False)

    await _update(services, user_id, {"email_reminders": True})
    user = await read_user(services, user_id)
    assert user is not None and user.email_reminders is True


async def test_writes_one_user_event(services: CommandServices) -> None:
    user_id = await register(services)
    result = await _update(services, user_id, {"locale": "sv", "plain_language": True})
    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", "update_preferences"]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.USER, str(user_id))


@pytest.mark.parametrize(
    "input",
    [
        {},
        {"locale": None},
        {"locale": "de"},
        {"plain_language": "sometimes"},
        {"email_reminders": None},
        {"email_reminders": "weekly"},
        {"theme": "dark"},
    ],
)
async def test_invalid_input(services: CommandServices, input: dict[str, object]) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await _update(services, user_id, input)


@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.system("test_job")])
async def test_only_the_user_changes_preferences(services: CommandServices, actor: Actor) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _update(services, user_id, {"locale": "en"}, actor)
    user = await read_user(services, user_id)
    assert user is not None and user.locale is Locale.FI


async def test_unknown_user(services: CommandServices) -> None:
    with pytest.raises(ObjectNotFoundError):
        await _update(services, new_id(), {"locale": "en"})
