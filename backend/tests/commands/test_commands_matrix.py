"""Every user command, from the registry: permissions and idempotency (phase 1 criterion).

The per-command files test the details; this file makes sure no command is left out. HTTP maps
the errors to 404 and 403 (`test_every_command_error_has_an_http_status`).
"""

from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOT_IMPLEMENTED,
    command_input,
    read_events,
    register,
    seed_fact,
    seed_source,
)

from raindeer.commands import registry
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    AgentMode,
    CommandServices,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType

ROUTABLE_COMMANDS = sorted(spec.name for spec in registry if spec.http_routable)
USER_COMMANDS = [name for name in ROUTABLE_COMMANDS if name not in NOT_IMPLEMENTED]
# Refused before the handler runs, so these include the unimplemented ones.
USER_ONLY_COMMANDS = [
    name for name in ROUTABLE_COMMANDS if registry.get(name).agent_mode is AgentMode.FORBIDDEN
]
# Commands whose input names no object of the user's, so there is no other user's object to
# try. The objects of create_draft and add_obligation are optional; their sources are tested
# below.
# post_chat_message's optional thread and context: test_commands_chat.py.
OPTIONAL_SOURCE = {"create_draft", "add_obligation", "post_chat_message"}
WITHOUT_OBJECT = {
    "answer_onboarding",
    "record_study_aid",
    "update_preferences",
    "export_case_file",
    "delete_account",
    "save_scenario",
}
# Commands whose input names the new object they create: a taken id is tested per command
# (test_commands_register_document.py).
CREATES_NAMED_OBJECT = {"register_document"}
WITH_OBJECT = [
    name
    for name in USER_COMMANDS
    if name not in WITHOUT_OBJECT | CREATES_NAMED_OBJECT | OPTIONAL_SOURCE
]


def _names_an_id(schema: Any) -> bool:
    if isinstance(schema, dict):
        return schema.get("format") == "uuid" or any(_names_an_id(v) for v in schema.values())
    if isinstance(schema, list):
        return any(_names_an_id(v) for v in schema)
    return False


async def _run(
    services: CommandServices, user_id: UUID, name: str, input: dict[str, Any], actor: Actor
) -> Any:
    return await dispatch(
        services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )


def test_commands_without_an_object_take_no_id() -> None:
    for name in WITHOUT_OBJECT:
        assert not _names_an_id(registry.get(name).input.model_json_schema()), name
    for name in OPTIONAL_SOURCE:
        assert _names_an_id(registry.get(name).input.model_json_schema()), name


@pytest.mark.parametrize("name", WITH_OBJECT)
async def test_another_users_object_is_not_found(services: CommandServices, name: str) -> None:
    owner = await register(services)
    other = await register(services)
    input = await command_input(services, owner, name)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, other, name, input, Actor.user(other))
    assert [event.command for event in await read_events(services, other)] == ["register_user"]


async def test_a_draft_from_another_users_object_is_not_found(services: CommandServices) -> None:
    owner = await register(services)
    other = await register(services)
    fact = await seed_fact(services, owner)
    input = {"type": "data_request", "source_object": {"type": "fact", "id": str(fact.id)}}

    with pytest.raises(ObjectNotFoundError):
        await _run(services, other, "create_draft", input, Actor.user(other))
    assert [event.command for event in await read_events(services, other)] == ["register_user"]


@pytest.mark.parametrize("type", [ObjectType.DOCUMENT, ObjectType.DECISION])
async def test_an_obligation_from_another_users_object_is_not_found(
    services: CommandServices, type: ObjectType
) -> None:
    owner = await register(services)
    other = await register(services)
    source = await seed_source(services, owner, type)
    input = await command_input(services, other, "add_obligation")
    input["source_object"] = {"type": type.value, "id": str(source.id)}

    with pytest.raises(ObjectNotFoundError):
        await _run(services, other, "add_obligation", input, Actor.user(other))
    assert [event.command for event in await read_events(services, other)] == ["register_user"]


@pytest.mark.parametrize("name", USER_ONLY_COMMANDS)
async def test_an_agent_may_not_call_a_user_only_command(
    services: CommandServices, name: str
) -> None:
    user_id = await register(services)
    input = await command_input(services, user_id, name)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, user_id, name, input, Actor.agent("test_agent"))
    assert [event.command for event in await read_events(services, user_id)] == ["register_user"]


@pytest.mark.parametrize("name", USER_COMMANDS)
async def test_a_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, name: str
) -> None:
    user_id = await register(services)
    input = await command_input(services, user_id, name)
    key = new_id()

    def run() -> Any:
        return dispatch(
            services, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=key
        )

    first = await run()
    events = await read_events(services, user_id)
    second = await run()

    assert not first.replayed and second.replayed
    assert (second.event_id, second.objects) == (first.event_id, first.objects)
    assert await read_events(services, user_id) == events
