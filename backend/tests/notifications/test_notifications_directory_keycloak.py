"""The Keycloak email directory against the dev realm (marker `keycloak`).

Needs `just up`, KEYCLOAK_TEST_USER_PASSWORD and RAINDEER_NOTIFIER_CLIENT_SECRET (the realm
re-imported with the `raindeer-notifier` client, task 4.8); skipped when they're missing or
Keycloak doesn't answer. CI has no Keycloak, so these run locally only (ADR-0019).
"""

import os
from collections.abc import AsyncIterator

import httpx
import httpx2
import jwt
import pytest

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.notifications.address import EmailAddress
from raindeer.notifications.directory import DirectoryError, KeycloakEmailDirectory

pytestmark = pytest.mark.keycloak

UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
DEFAULT_ISSUER = "http://localhost:8080/realms/raindeer"

# tests/conftest.py makes every real `httpx2` transport refuse to send; this one is captured at
# import, before that guard, and is used only to reach the dev Keycloak.
_SEND = httpx2.AsyncHTTPTransport.handle_async_request


class _KeycloakTransport(httpx2.AsyncHTTPTransport):
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await _SEND(self, request)


def _issuer() -> str:
    return os.environ.get("RAINDEER_OIDC_ISSUER") or DEFAULT_ISSUER


async def _aino_sub(issuer: str) -> str:
    password = os.environ.get("KEYCLOAK_TEST_USER_PASSWORD")
    if not password:
        pytest.skip("KEYCLOAK_TEST_USER_PASSWORD is not set (see infra/compose/.env.example)")
    try:
        async with httpx.AsyncClient(timeout=5) as keycloak:
            response = await keycloak.post(
                f"{issuer}/protocol/openid-connect/token",
                data={
                    "grant_type": "password",
                    "client_id": "raindeer-dev",
                    "username": "aino.testi",
                    "password": password,
                },
            )
    except httpx.ConnectError:
        pytest.skip(f"Keycloak is not reachable at {issuer} (just up)")
    assert response.status_code == 200, "raindeer-dev password grant failed"
    claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
    return str(claims["sub"])


@pytest.fixture
async def directory() -> AsyncIterator[KeycloakEmailDirectory]:
    if not os.environ.get("RAINDEER_NOTIFIER_CLIENT_SECRET"):
        pytest.skip("RAINDEER_NOTIFIER_CLIENT_SECRET is not set (see infra/compose/.env.example)")
    settings = Settings(database_url=UNUSED_DATABASE_URL, oidc_issuer=_issuer())
    directory = KeycloakEmailDirectory.from_settings(settings, transport=_KeycloakTransport())
    yield directory
    await directory.aclose()


async def _notifier_token() -> str:
    async with httpx.AsyncClient(timeout=5) as keycloak:
        response = await keycloak.post(
            f"{_issuer()}/protocol/openid-connect/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "raindeer-notifier",
                "client_secret": os.environ["RAINDEER_NOTIFIER_CLIENT_SECRET"],
            },
        )
    assert response.status_code == 200, (
        "raindeer-notifier client credentials failed: re-import the realm (owner checklist, 4.8)"
    )
    return str(response.json()["access_token"])


async def test_the_directory_returns_the_test_users_verified_address(
    directory: KeycloakEmailDirectory,
) -> None:
    sub = await _aino_sub(_issuer())

    try:
        address = await directory.verified_address(sub)
    except DirectoryError as error:
        pytest.fail(
            f"{error.reason}: is the realm re-imported with raindeer-notifier and the secret in "
            "infra/compose/.env the one Keycloak has? (owner checklist, task 4.8)"
        )

    assert address == EmailAddress("aino.testi@example.com")


async def test_an_unknown_id_has_no_address(directory: KeycloakEmailDirectory) -> None:
    await _aino_sub(_issuer())  # skips when Keycloak isn't up

    assert await directory.verified_address(str(new_id())) is None


@pytest.mark.parametrize(
    "path",
    [
        "/admin/realms/raindeer/clients",
        "/admin/realms/raindeer/roles",
        "/admin/realms/raindeer/events",
        "/admin/realms/raindeer/client-scopes",
        "/admin/realms/raindeer/authentication/flows",
        "/admin/realms/master/users",
    ],
)
async def test_the_notifier_can_read_nothing_but_users(
    directory: KeycloakEmailDirectory, path: str
) -> None:
    sub = await _aino_sub(_issuer())
    token = await _notifier_token()
    base = _issuer().rpartition("/realms/")[0]

    async with httpx.AsyncClient(
        base_url=base, timeout=5, headers={"Authorization": f"Bearer {token}"}
    ) as keycloak:
        users = await keycloak.get(f"/admin/realms/raindeer/users/{sub}")
        other = await keycloak.get(path)
        write = await keycloak.put(
            f"/admin/realms/raindeer/users/{sub}", json={"firstName": "Changed"}
        )

    assert users.status_code == 200
    assert other.status_code == 403, f"{path} answered {other.status_code}"
    assert write.status_code == 403


async def test_the_notifier_has_no_password_grant(directory: KeycloakEmailDirectory) -> None:
    await _aino_sub(_issuer())  # skips when Keycloak isn't up

    async with httpx.AsyncClient(timeout=5) as keycloak:
        response = await keycloak.post(
            f"{_issuer()}/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "raindeer-notifier",
                "client_secret": os.environ["RAINDEER_NOTIFIER_CLIENT_SECRET"],
                "username": "aino.testi",
                "password": os.environ["KEYCLOAK_TEST_USER_PASSWORD"],
            },
        )

    assert response.status_code in (400, 401)
    assert "access_token" not in response.json()
