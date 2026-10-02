"""The current-user dependency (ADR-0010): bearer token → user by subject → register_user.

Tokens are signed with a local key and served by a stub JWKS; the last test uses the dev
Keycloak (marker `keycloak`) and is skipped when it isn't reachable.
"""

import asyncio
import base64
import dataclasses
import os
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from command_support import Committed, read_events
from fastapi import FastAPI
from sqlalchemy import text

from auth_support import (
    ISSUER,
    KID,
    JwksStub,
    hs256_token,
    jwks_server,
    new_rsa_key,
    public_jwk,
    public_pem,
    signed_token,
    unsigned_token,
)
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, Registry
from raindeer.config import Settings
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.ids import new_id

TEST_MASTER_KEY = base64.b64encode(bytes(32)).decode()
KEY = new_rsa_key()
TIMEOUT = 10


def _new_sub() -> str:
    return f"TEST-{new_id()}"


def _app(database_url: str, services: CommandServices, jwks_url: str | None) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        master_key=TEST_MASTER_KEY,
        oidc_issuer=ISSUER,
        oidc_jwks_url=jwks_url,
    )
    app = create_app(settings)
    app.dependency_overrides[get_command_services] = lambda: services
    return app


@pytest.fixture
def stub() -> Iterator[JwksStub]:
    with jwks_server(public_jwk(KEY)) as stub:
        yield stub


@pytest.fixture
def app(services: CommandServices, migrated_database: str, stub: JwksStub) -> FastAPI:
    return _app(migrated_database, services, stub.url)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with _client(app) as client:
        yield client


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _update_preferences(
    client: httpx.AsyncClient, authorization: str | None
) -> httpx.Response:
    headers = {"Idempotency-Key": str(new_id())}
    if authorization is not None:
        headers["Authorization"] = authorization
    body = {"locale": "en"}
    return await client.post("/v1/commands/update_preferences", json=body, headers=headers)


async def _user_id(services: CommandServices, sub: str) -> UUID:
    async with services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(sub)
    assert user is not None
    return user.id


@pytest.mark.parametrize("authorization", [None, "Basic dXNlcjpwYXNz", "Bearer"])
async def test_without_a_bearer_token_the_request_is_401(
    client: httpx.AsyncClient, authorization: str | None
) -> None:
    response = await _update_preferences(client, authorization)
    assert response.status_code == 401
    assert response.json() == {"detail": "not_authenticated"}
    assert response.headers["www-authenticate"] == "Bearer"


# Built when the test runs, so a slow suite can't turn one rejection into another.
@pytest.mark.parametrize(
    "make_token",
    [
        lambda: signed_token(KEY, exp=1),
        lambda: signed_token(KEY, aud="raindeer-web"),
        lambda: signed_token(new_rsa_key()),
        unsigned_token,
        lambda: hs256_token(public_pem(KEY)),
        lambda: "not-a-token",
    ],
    ids=["expired", "audience", "signature", "alg-none", "hs256", "malformed"],
)
async def test_an_invalid_token_is_401(
    client: httpx.AsyncClient, services: CommandServices, make_token: Callable[[], str]
) -> None:
    token = make_token()
    async with services.session_factory() as session:
        users_before = await session.scalar(text("SELECT count(*) FROM users"))

    response = await _update_preferences(client, f"Bearer {token}")

    assert response.status_code == 401
    assert response.json() == {"detail": "invalid_token"}
    assert response.headers["www-authenticate"] == 'Bearer error="invalid_token"'
    async with services.session_factory() as session:
        assert await session.scalar(text("SELECT count(*) FROM users")) == users_before


async def test_unreachable_keys_are_503(services: CommandServices, migrated_database: str) -> None:
    with jwks_server() as closed:
        url = closed.url
    app = _app(migrated_database, services, url)
    async with _client(app) as client:
        response = await _update_preferences(client, f"Bearer {signed_token(KEY)}")
    assert response.status_code == 503
    assert response.json() == {"detail": "auth_unavailable"}


async def test_the_first_request_registers_the_user(
    client: httpx.AsyncClient, services: CommandServices
) -> None:
    sub = _new_sub()

    response = await _update_preferences(client, f"Bearer {signed_token(KEY, sub=sub)}")

    assert response.status_code == 200
    user_id = await _user_id(services, sub)
    registered, updated = await read_events(services, user_id)
    assert (registered.command, registered.actor_kind) == ("register_user", "system")
    assert (updated.command, updated.actor_kind, updated.actor_id) == (
        "update_preferences",
        "user",
        str(user_id),
    )
    async with services.session_factory() as session:
        assert await UserKeyRepository(session).get(user_id) is not None


async def test_later_requests_reuse_the_user(
    client: httpx.AsyncClient, services: CommandServices
) -> None:
    authorization = f"Bearer {signed_token(KEY, sub=_new_sub())}"

    first = await _update_preferences(client, authorization)
    second = await _update_preferences(client, authorization)

    assert (first.status_code, second.status_code) == (200, 200)
    user_id = first.json()["objects"][0]["id"]
    assert second.json()["objects"][0]["id"] == user_id
    commands = [e.command for e in await read_events(services, UUID(user_id))]
    assert commands == ["register_user", "update_preferences", "update_preferences"]


async def test_after_deletion_the_same_login_gets_a_new_empty_user(
    client: httpx.AsyncClient, services: CommandServices
) -> None:
    # delete_account clears the tombstone's subject (ADR-0009), so the next request with the
    # same token registers a new user instead of reaching the deleted one.
    sub = _new_sub()
    headers = {
        "Authorization": f"Bearer {signed_token(KEY, sub=sub)}",
        "Idempotency-Key": str(new_id()),
    }
    deleted = await client.post(
        "/v1/commands/delete_account", json={"confirm": True}, headers=headers
    )
    assert deleted.status_code == 200
    old_id = UUID(deleted.json()["objects"][0]["id"])

    file = await client.get("/v1/file", headers={"Authorization": headers["Authorization"]})

    assert file.status_code == 200
    assert file.json() == {"facts": []}
    new_user_id = await _user_id(services, sub)
    assert new_user_id != old_id
    assert [e.command for e in await read_events(services, new_user_id)] == ["register_user"]
    assert [e.command for e in await read_events(services, old_id)] == ["delete_account"]


def _racing_registration() -> Registry:
    """The app's registry, but both first `register_user` lookups wait for each other."""
    barrier = asyncio.Barrier(2)
    spec = registry.get("register_user")
    assert spec.existing_user is not None
    lookup = spec.existing_user
    calls = 0

    async def existing_user(session: Any, input: Any) -> Any:
        nonlocal calls
        found = await lookup(session, input)
        calls += 1
        if calls <= 2:
            await barrier.wait()
        return found

    racing = Registry()
    for other in registry:
        racing.add(
            other if other is not spec else dataclasses.replace(spec, existing_user=existing_user)
        )
    return racing


async def test_concurrent_first_requests_create_one_user_and_one_key(
    committed: Committed, migrated_database: str, stub: JwksStub
) -> None:
    sub = _new_sub()
    committed.keycloak_subs.append(sub)
    services = dataclasses.replace(committed.services, registry=_racing_registration())
    authorization = f"Bearer {signed_token(KEY, sub=sub)}"

    async with _client(_app(migrated_database, services, stub.url)) as client:
        async with asyncio.timeout(TIMEOUT):
            responses = await asyncio.gather(
                *(_update_preferences(client, authorization) for _ in range(2))
            )

    assert [r.status_code for r in responses] == [200, 200]
    async with services.session_factory() as session:
        count = "SELECT count(*) FROM users WHERE keycloak_sub = :sub"
        assert await session.scalar(text(count), {"sub": sub}) == 1
    user_id = await _user_id(services, sub)
    async with services.session_factory() as session:
        count = "SELECT count(*) FROM user_keys WHERE user_id = :user_id"
        assert await session.scalar(text(count), {"user_id": user_id}) == 1
    commands = sorted(e.command for e in await read_events(services, user_id))
    assert commands == ["register_user", "update_preferences", "update_preferences"]


async def test_auth_logs_hold_no_token_or_claim_values(
    services: CommandServices,
    migrated_database: str,
    stub: JwksStub,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    sub = "TEST-sub-log-sentinel-" + str(new_id())
    tokens = [
        signed_token(KEY, sub=sub, exp=1),
        signed_token(KEY, sub=sub, aud="TEST-aud-sentinel"),
        signed_token(KEY, sub=sub, iss="http://TEST-iss-sentinel.test"),
        signed_token(KEY, sub=sub, kid="TEST-kid-sentinel"),
        signed_token(new_rsa_key(), sub=sub, kid=KID),
        unsigned_token(sub=sub),
        hs256_token(public_pem(KEY), sub=sub),
        signed_token(KEY, sub=sub),
    ]
    # create_app configures logging here, so its handler writes to the captured stdout.
    app = _app(migrated_database, services, stub.url)
    async with _client(app) as client:
        statuses = [(await _update_preferences(client, f"Bearer {t}")).status_code for t in tokens]

    assert statuses == [401] * 7 + [200]
    captured = capsys.readouterr()
    output = captured.out + captured.err + caplog.text
    assert output.count('"token_rejected"') == 7
    forbidden = [*tokens, sub, "TEST-aud-sentinel", "TEST-iss-sentinel", "TEST-kid-sentinel"]
    # Token segments too: a logged header or payload alone would leak claims.
    forbidden += [segment for t in tokens for segment in t.split(".") if segment]
    for value in forbidden:
        assert value not in output


def test_openapi_declares_the_bearer_scheme(app: FastAPI) -> None:
    schema = app.openapi()
    assert schema["components"]["securitySchemes"] == {
        "HTTPBearer": {"type": "http", "scheme": "bearer"}
    }
    operation = schema["paths"]["/v1/commands/update_preferences"]["post"]
    assert operation["security"] == [{"HTTPBearer": []}]


@pytest.mark.keycloak
async def test_a_dev_keycloak_token_is_accepted(
    services: CommandServices, migrated_database: str
) -> None:
    issuer = os.environ.get("RAINDEER_OIDC_ISSUER") or "http://localhost:8080/realms/raindeer"
    password = os.environ.get("KEYCLOAK_TEST_USER_PASSWORD")
    if not password:
        pytest.skip("KEYCLOAK_TEST_USER_PASSWORD is not set (see infra/compose/.env.example)")
    try:
        async with httpx.AsyncClient(timeout=5) as keycloak:
            token_response = await keycloak.post(
                f"{issuer}/protocol/openid-connect/token",
                data={
                    "grant_type": "password",
                    "client_id": "raindeer-dev",
                    "username": "aino.testi",
                    "password": password,
                    "scope": "openid",
                },
            )
    except httpx.ConnectError:
        pytest.skip(f"Keycloak is not reachable at {issuer} (just up)")
    assert token_response.status_code == 200, "raindeer-dev password grant failed"
    tokens = token_response.json()
    app = create_app(
        Settings(database_url=migrated_database, master_key=TEST_MASTER_KEY, oidc_issuer=issuer)
    )
    app.dependency_overrides[get_command_services] = lambda: services

    async with _client(app) as client:
        accepted = await _update_preferences(client, f"Bearer {tokens['access_token']}")
        # The audience mapper adds raindeer-api to access tokens only.
        id_token = await _update_preferences(client, f"Bearer {tokens['id_token']}")

    assert accepted.status_code == 200
    user_id = UUID(accepted.json()["objects"][0]["id"])
    commands = [e.command for e in await read_events(services, user_id)]
    assert commands == ["register_user", "update_preferences"]
    assert id_token.status_code == 401
