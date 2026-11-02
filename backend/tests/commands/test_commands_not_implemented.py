"""Commands published with the agents' contract (task 7.1) refuse with `not_implemented` and
leave nothing behind, for users and for agents alike, until their tasks land."""

import pytest
from command_support import NOT_IMPLEMENTED, command_input, read_events, register

from raindeer.commands import registry
from raindeer.commands._framework import (
    Actor,
    AgentMode,
    CommandServices,
    NotImplementedYetError,
    dispatch,
)
from raindeer.domain.ids import new_id

AGENT_CALLABLE = sorted(
    name for name in NOT_IMPLEMENTED if registry.get(name).agent_mode is not AgentMode.FORBIDDEN
)


@pytest.mark.parametrize("name", sorted(NOT_IMPLEMENTED))
async def test_a_user_call_is_refused_without_an_event(
    services: CommandServices, name: str
) -> None:
    user_id = await register(services)
    input = await command_input(services, user_id, name)
    events = await read_events(services, user_id)

    with pytest.raises(NotImplementedYetError):
        await dispatch(
            services,
            name,
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert await read_events(services, user_id) == events


@pytest.mark.parametrize("name", AGENT_CALLABLE)
async def test_an_agent_call_is_refused_without_an_event(
    services: CommandServices, name: str
) -> None:
    user_id = await register(services)
    input = await command_input(services, user_id, name)
    events = await read_events(services, user_id)

    with pytest.raises(NotImplementedYetError):
        await dispatch(
            services,
            name,
            input,
            actor=Actor.agent("test_agent"),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert await read_events(services, user_id) == events
