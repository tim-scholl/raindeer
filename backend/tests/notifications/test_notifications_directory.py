"""The Keycloak email directory on a fake Keycloak (`MockTransport`), and the in-memory fake.

The tests against the dev realm are in test_notifications_directory_keycloak.py.
"""

import logging
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx2
import pytest
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.notifications.address import EmailAddress
from raindeer.notifications.directory import (
    DirectoryConfigMissingError,
    DirectoryError,
    InMemoryEmailDirectory,
    KeycloakEmailDirectory,
)

UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
ISSUER = "http://keycloak.test/realms/raindeer"
TOKEN_URL = f"{ISSUER}/protocol/openid-connect/token"
ADDRESS = "aino.testi@example.com"
SUB = str(new_id())
USER_PATH = f"/admin/realms/raindeer/users/{SUB}"

Handler = Callable[[httpx2.Request], httpx2.Response]


class FakeKeycloak:
    """Answers the token and user requests; records each request's path and form."""

    def __init__(self) -> None:
        self.token_status = 200
        self.expires_in = 300
        self.user_status = 200
        self.user: dict[str, object] = {
            "id": SUB,
            "username": "aino.testi",
            "firstName": "Aino",
            "email": ADDRESS,
            "emailVerified": True,
        }
        # Answers the next user requests with these statuses first, e.g. [401] for a revoked token.
        self.user_statuses: list[int] = []
        self.tokens_issued = 0
        self.requests: list[httpx2.Request] = []
        self.error: Exception | None = None

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if str(request.url) == TOKEN_URL:
            if self.token_status != 200:
                return httpx2.Response(self.token_status, json={"error": "invalid_client"})
            self.tokens_issued += 1
            token = f"token-{self.tokens_issued}"
            return httpx2.Response(200, json={"access_token": token, "expires_in": self.expires_in})
        if request.url.path.startswith("/admin/realms/raindeer/users/"):
            status = self.user_statuses.pop(0) if self.user_statuses else self.user_status
            if status != 200:
                return httpx2.Response(status, json={"error": "nope"})
            if request.url.path != USER_PATH:
                return httpx2.Response(404, json={"error": "User not found"})
            return httpx2.Response(200, json=self.user)
        return httpx2.Response(404)

    @property
    def bearer_tokens(self) -> list[str]:
        return [r.headers["Authorization"] for r in self.requests if "Authorization" in r.headers]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _directory(keycloak: FakeKeycloak, clock: Clock | None = None) -> KeycloakEmailDirectory:
    return KeycloakEmailDirectory(
        issuer=ISSUER,
        client_id="raindeer-notifier",
        client_secret=SecretStr("TEST-secret"),
        transport=httpx2.MockTransport(keycloak.handle),
        clock=clock or Clock(),
    )


async def test_returns_the_verified_address() -> None:
    keycloak = FakeKeycloak()

    address = await _directory(keycloak).verified_address(SUB)

    assert address == EmailAddress(ADDRESS)
    token_request, user_request = keycloak.requests
    assert parse_qs(token_request.content.decode()) == {
        "grant_type": ["client_credentials"],
        "client_id": ["raindeer-notifier"],
        "client_secret": ["TEST-secret"],
    }
    assert user_request.method == "GET"
    assert user_request.url.path == USER_PATH
    assert user_request.headers["Authorization"] == "Bearer token-1"


@pytest.mark.parametrize(
    "user",
    [
        {"email": ADDRESS, "emailVerified": False},
        {"email": ADDRESS},
        {"emailVerified": True},
        {"email": "", "emailVerified": True},
        {"email": "not an address", "emailVerified": True},
    ],
)
async def test_no_usable_verified_address_is_none(user: dict[str, object]) -> None:
    keycloak = FakeKeycloak()
    keycloak.user = user

    assert await _directory(keycloak).verified_address(SUB) is None


async def test_an_unknown_user_is_none() -> None:
    keycloak = FakeKeycloak()

    assert await _directory(keycloak).verified_address(str(new_id())) is None


async def test_a_sub_that_isnt_a_keycloak_id_is_refused_before_any_request() -> None:
    keycloak = FakeKeycloak()

    with pytest.raises(ValueError):
        await _directory(keycloak).verified_address("../clients")

    assert keycloak.requests == []


async def test_the_token_is_reused_until_shortly_before_it_expires() -> None:
    keycloak = FakeKeycloak()
    clock = Clock()
    directory = _directory(keycloak, clock)

    await directory.verified_address(SUB)
    clock.now += 250
    await directory.verified_address(SUB)
    clock.now += 30  # 280 s: within the margin before the 300 s expiry
    await directory.verified_address(SUB)

    assert keycloak.tokens_issued == 2
    assert keycloak.bearer_tokens == ["Bearer token-1", "Bearer token-1", "Bearer token-2"]


async def test_a_rejected_token_is_renewed_once() -> None:
    keycloak = FakeKeycloak()
    directory = _directory(keycloak)
    await directory.verified_address(SUB)
    keycloak.user_statuses = [401]

    assert await directory.verified_address(SUB) == EmailAddress(ADDRESS)
    assert keycloak.bearer_tokens == ["Bearer token-1", "Bearer token-1", "Bearer token-2"]


async def test_a_token_rejected_twice_is_an_auth_failure() -> None:
    keycloak = FakeKeycloak()
    keycloak.user_status = 401

    with pytest.raises(DirectoryError) as raised:
        await _directory(keycloak).verified_address(SUB)

    assert raised.value.reason == "directory_auth_failed"
    assert keycloak.tokens_issued == 2


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (lambda k: setattr(k, "token_status", 401), "directory_auth_failed"),
        (lambda k: setattr(k, "token_status", 400), "directory_auth_failed"),
        (lambda k: setattr(k, "token_status", 503), "directory_unavailable"),
        (lambda k: setattr(k, "user_status", 403), "directory_auth_failed"),
        (lambda k: setattr(k, "user_status", 500), "directory_unavailable"),
        (lambda k: setattr(k, "user_status", 429), "directory_unavailable"),
        (lambda k: setattr(k, "error", httpx2.ConnectError("refused")), "directory_unavailable"),
        (lambda k: setattr(k, "error", httpx2.ReadTimeout("slow")), "directory_unavailable"),
    ],
)
async def test_failures_map_to_reason_codes(
    setup: Callable[[FakeKeycloak], None], reason: str
) -> None:
    keycloak = FakeKeycloak()
    setup(keycloak)

    with pytest.raises(DirectoryError) as raised:
        await _directory(keycloak).verified_address(SUB)

    assert raised.value.reason == reason
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


async def test_a_malformed_answer_is_unavailable_and_holds_no_address() -> None:
    keycloak = FakeKeycloak()
    keycloak.user = {"email": ADDRESS, "emailVerified": "maybe"}

    with pytest.raises(DirectoryError) as raised:
        await _directory(keycloak).verified_address(SUB)

    assert raised.value.reason == "directory_unavailable"
    assert raised.value.__context__ is None
    assert ADDRESS not in str(raised.value)


async def test_a_lookup_logs_no_address(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    keycloak = FakeKeycloak()

    with caplog.at_level(logging.DEBUG):
        address = await _directory(keycloak).verified_address(SUB)

    assert address is not None
    captured = capsys.readouterr()
    assert ADDRESS not in caplog.text + captured.out + captured.err
    assert "TEST-secret" not in caplog.text + captured.out + captured.err


def test_from_settings_derives_the_keycloak_urls_from_the_issuer() -> None:
    settings = Settings(
        database_url=UNUSED_DATABASE_URL,
        oidc_issuer=ISSUER,
        notifier_client_secret="TEST-secret",
    )

    directory = KeycloakEmailDirectory.from_settings(settings)

    assert directory.token_url == TOKEN_URL
    assert directory.users_url == "http://keycloak.test/admin/realms/raindeer/users"


@pytest.mark.parametrize(
    "values",
    [
        {"oidc_issuer": None, "notifier_client_secret": "TEST-secret"},
        {"oidc_issuer": ISSUER, "notifier_client_secret": None},
        {"oidc_issuer": "http://keycloak.test/auth", "notifier_client_secret": "TEST-secret"},
    ],
)
def test_from_settings_refuses_incomplete_settings(values: dict[str, str | None]) -> None:
    settings = Settings(database_url=UNUSED_DATABASE_URL, **values)  # type: ignore[arg-type]

    with pytest.raises(DirectoryConfigMissingError):
        KeycloakEmailDirectory.from_settings(settings)


async def test_the_in_memory_directory_holds_verified_addresses_only() -> None:
    verified, unverified = str(new_id()), str(new_id())
    directory = InMemoryEmailDirectory(
        {verified: (ADDRESS, True), unverified: ("eero.testi@example.com", False)}
    )

    assert await directory.verified_address(verified) == EmailAddress(ADDRESS)
    assert await directory.verified_address(unverified) is None
    assert await directory.verified_address(str(new_id())) is None

    directory.fail_with = DirectoryError("directory_unavailable")
    with pytest.raises(DirectoryError):
        await directory.verified_address(verified)
