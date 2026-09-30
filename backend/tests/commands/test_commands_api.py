"""POST /v1/commands/<name>: one typed route per user command, errors mapped as in ADR-0008.

The principal is a test override (token validation: test_commands_auth.py); command services
share the test connection.
"""

import base64
from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from command_support import SENTINEL, read_events, register
from fastapi import FastAPI

from raindeer.api.app import create_app
from raindeer.api.commands import ERROR_STATUS, error_status
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import (
    ActorNotPermittedError,
    CommandError,
    CommandServices,
    IdempotencyConflictError,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    UnknownCommandError,
)
from raindeer.config import Settings
from raindeer.domain.ids import new_id

TEST_MASTER_KEY = base64.b64encode(bytes(32)).decode()


@pytest.fixture
def app(services: CommandServices, migrated_database: str) -> FastAPI:
    settings = Settings(
        database_url=migrated_database,
        master_key=TEST_MASTER_KEY,
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    app = create_app(settings)
    app.dependency_overrides[get_command_services] = lambda: services
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _sign_in(app: FastAPI, user_id: UUID) -> None:
    app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)


async def _post(
    client: httpx.AsyncClient, name: str, body: object, key: UUID | str | None = None
) -> httpx.Response:
    headers = {} if key is None else {"Idempotency-Key": str(key)}
    return await client.post(f"/v1/commands/{name}", json=body, headers=headers)


async def test_update_preferences(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)

    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())

    assert response.status_code == 200
    body = response.json()
    (event,) = [e for e in await read_events(services, user_id) if e.command != "register_user"]
    assert body == {
        "event_id": str(event.id),
        "replayed": False,
        "objects": [{"type": "user", "id": str(user_id), "status": "active"}],
    }
    assert (event.actor_kind, event.actor_id) == ("user", str(user_id))


async def test_replay_and_conflict(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    key = new_id()

    first = await _post(client, "update_preferences", {"locale": "en"}, key)
    again = await _post(client, "update_preferences", {"locale": "en"}, key)
    other = await _post(client, "update_preferences", {"locale": "sv"}, key)

    assert again.status_code == 200
    assert again.json() == {**first.json(), "replayed": True}
    assert other.status_code == 409
    assert other.json() == {"detail": "idempotency_conflict"}
    assert len(await read_events(services, user_id)) == 2


async def test_idempotency_key_is_required(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    _sign_in(app, await register(services))
    missing = await _post(client, "update_preferences", {"locale": "en"})
    malformed = await _post(client, "update_preferences", {"locale": "en"}, "not-a-uuid")
    assert missing.status_code == 422
    assert malformed.status_code == 422
    assert "not-a-uuid" not in malformed.text


async def test_invalid_body_is_422_without_input_values(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    _sign_in(app, await register(services))
    response = await _post(
        client, "update_preferences", {"locale": SENTINEL, "note": SENTINEL}, new_id()
    )
    assert response.status_code == 422
    assert SENTINEL not in response.text
    locations = {tuple(error["loc"]) for error in response.json()["detail"]}
    assert locations == {("body", "locale"), ("body", "note")}


@pytest.mark.parametrize("name", ["register_user", "no_such_command"])
async def test_system_only_and_unknown_commands_are_not_routes(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, name: str
) -> None:
    _sign_in(app, await register(services))
    response = await _post(client, name, {"keycloak_sub": "TEST-x"}, new_id())
    assert response.status_code == 404


async def test_unknown_user_is_404(app: FastAPI, client: httpx.AsyncClient) -> None:
    _sign_in(app, new_id())
    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())
    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


async def test_without_a_principal_the_request_is_401(client: httpx.AsyncClient) -> None:
    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_openapi_has_a_typed_route_per_user_command(app: FastAPI) -> None:
    schema = app.openapi()
    command_paths = {path for path in schema["paths"] if path.startswith("/v1/commands/")}
    assert command_paths == {"/v1/commands/update_preferences"}
    operation = schema["paths"]["/v1/commands/update_preferences"]["post"]
    assert operation["operationId"] == "update_preferences"
    body_schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert body_schema == {"$ref": "#/components/schemas/UpdatePreferences"}
    assert {"locale", "plain_language"} <= set(
        schema["components"]["schemas"]["UpdatePreferences"]["properties"]
    )
    response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert response_schema == {"$ref": "#/components/schemas/CommandResult"}
    header = next(p for p in operation["parameters"] if p["in"] == "header")
    assert (header["name"], header["required"]) == ("idempotency-key", True)


def _all_subclasses(cls: type) -> set[type]:
    return {sub for direct in cls.__subclasses__() for sub in {direct, *_all_subclasses(direct)}}


def test_every_command_error_has_an_http_status() -> None:
    assert _all_subclasses(CommandError) <= set(ERROR_STATUS)


# ADR-0008, "Errors".
@pytest.mark.parametrize(
    ("error", "status"),
    [
        (UnknownCommandError("x"), 404),
        (InvalidInputError("x", []), 422),
        (ActorNotPermittedError("x"), 403),
        (ObjectNotFoundError("x"), 404),
        (TransitionNotAllowedError("x"), 409),
        (IdempotencyConflictError("x"), 409),
    ],
)
def test_error_statuses_follow_the_adr(error: CommandError, status: int) -> None:
    assert error_status(error) == status


def test_a_subclass_gets_its_parents_status() -> None:
    class StaleObjectError(ObjectNotFoundError):
        pass

    assert error_status(StaleObjectError("x")) == 404
