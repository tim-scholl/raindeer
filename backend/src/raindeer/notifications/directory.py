"""Reading a user's verified email address at send time (ADR-0019).

`KeycloakEmailDirectory` signs in as the `raindeer-notifier` service account (client credentials,
`realm-management` `view-users` only) and reads one user by Keycloak id. Only `email` and
`emailVerified` are kept; an unverified address isn't used. The address is returned as an
`EmailAddress` and never logged, stored or traced; failures carry a reason code only and are
raised outside the `except` block, so no response body or request travels with them.
"""

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol, Self
from urllib.parse import urlsplit
from uuid import UUID

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, ValidationError

from raindeer.config import Settings
from raindeer.notifications.address import EmailAddress

# `directory_unavailable`: worth retrying (connection, timeout, 429, 5xx, a malformed answer).
# `directory_auth_failed`: the client's secret or roles are wrong; a retry won't help.
DirectoryReason = Literal["directory_unavailable", "directory_auth_failed"]

_TIMEOUT_SECONDS = 5.0
# A token is renewed this long before Keycloak says it expires.
_EXPIRY_MARGIN_SECONDS = 30.0


class DirectoryError(Exception):
    """The lookup failed; `reason` says why. Never carries the address."""

    def __init__(self, reason: DirectoryReason) -> None:
        super().__init__(reason)
        self.reason: DirectoryReason = reason


class DirectoryConfigMissingError(RuntimeError):
    """RAINDEER_OIDC_ISSUER or RAINDEER_NOTIFIER_CLIENT_SECRET is missing or unusable."""


class EmailDirectory(Protocol):
    async def verified_address(self, keycloak_sub: str) -> EmailAddress | None:
        """The user's verified address; None for an unknown user or no verified address.
        Raises `DirectoryError` when the directory can't answer, and `ValueError` for a
        `keycloak_sub` that isn't a Keycloak id (a UUID)."""
        ...


class _Token(BaseModel):
    model_config = ConfigDict(extra="ignore")

    access_token: str = Field(min_length=1)
    expires_in: float = Field(gt=0)


class _User(BaseModel):
    """The two fields read from Keycloak's user representation; the rest is dropped."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    email: str | None = None
    email_verified: StrictBool = Field(default=False, alias="emailVerified")


def _status_reason(status: int) -> DirectoryReason:
    if status in (400, 401, 403):
        return "directory_auth_failed"
    return "directory_unavailable"


class _TokenRejectedError(Exception):
    """The admin API answered 401 to a cached token."""

    def __init__(self, token: str) -> None:
        super().__init__("token rejected")
        self.token = token


class KeycloakEmailDirectory:
    def __init__(
        self,
        *,
        issuer: str,
        client_id: str,
        client_secret: SecretStr,
        transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        base, _, realm = issuer.rpartition("/realms/")
        if not base or not realm or "/" in realm:
            raise DirectoryConfigMissingError(
                "RAINDEER_OIDC_ISSUER must end in /realms/<realm>, e.g. "
                "http://localhost:8080/realms/raindeer"
            )
        self.token_url = f"{issuer}/protocol/openid-connect/token"
        self.users_url = f"{base}/admin/realms/{realm}/users"
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._http = httpx2.AsyncClient(transport=transport, timeout=_TIMEOUT_SECONDS)
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._token_lock = asyncio.Lock()

    @classmethod
    def from_settings(
        cls, settings: Settings, transport: httpx2.AsyncBaseTransport | None = None
    ) -> Self:
        if settings.oidc_issuer is None or settings.notifier_client_secret is None:
            raise DirectoryConfigMissingError(
                "RAINDEER_OIDC_ISSUER and RAINDEER_NOTIFIER_CLIENT_SECRET must both be set "
                "(ADR-0019; see infra/compose/.env.example)"
            )
        if urlsplit(settings.oidc_issuer).scheme not in ("http", "https"):
            raise DirectoryConfigMissingError("RAINDEER_OIDC_ISSUER must be an http(s) URL")
        return cls(
            issuer=settings.oidc_issuer,
            client_id=settings.notifier_client_id,
            client_secret=settings.notifier_client_secret,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def verified_address(self, keycloak_sub: str) -> EmailAddress | None:
        # Keycloak ids are UUIDs; anything else could change the admin path.
        user_id = UUID(keycloak_sub)
        try:
            return await self._lookup(user_id)
        except _TokenRejectedError as rejected:
            # Another lookup may have fetched a fresh token meanwhile; keep that one.
            if self._token == rejected.token:
                self._token = None
        try:
            return await self._lookup(user_id)
        except _TokenRejectedError:
            pass
        raise DirectoryError("directory_auth_failed")

    async def _lookup(self, user_id: UUID) -> EmailAddress | None:
        token = await self._current_token()
        response = await self._send(
            self._http.build_request(
                "GET", f"{self.users_url}/{user_id}", headers={"Authorization": f"Bearer {token}"}
            )
        )
        if response.status_code == 401:
            raise _TokenRejectedError(token)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise DirectoryError(_status_reason(response.status_code))
        user = _parse(_User, response)
        if not user.email_verified or not user.email:
            return None
        try:
            return EmailAddress(user.email)
        except ValueError:
            return None

    async def _current_token(self) -> str:
        async with self._token_lock:
            if self._token is None or self._clock() >= self._token_expires_at:
                self._token = None
                response = await self._send(
                    self._http.build_request(
                        "POST",
                        self.token_url,
                        data={
                            "grant_type": "client_credentials",
                            "client_id": self._client_id,
                            "client_secret": self._client_secret.get_secret_value(),
                        },
                    )
                )
                if response.status_code != 200:
                    raise DirectoryError(_status_reason(response.status_code))
                token = _parse(_Token, response)
                self._token = token.access_token
                self._token_expires_at = self._clock() + token.expires_in - _EXPIRY_MARGIN_SECONDS
            return self._token

    async def _send(self, request: httpx2.Request) -> httpx2.Response:
        response: httpx2.Response | None = None
        with contextlib.suppress(httpx2.HTTPError):
            response = await self._http.send(request)
        if response is None:
            raise DirectoryError("directory_unavailable")
        return response


def _parse[M: BaseModel](model: type[M], response: httpx2.Response) -> M:
    """A malformed answer is `directory_unavailable`; the validation error (which would echo the
    input, address included) is dropped."""
    parsed: M | None = None
    with contextlib.suppress(ValidationError):
        parsed = model.model_validate_json(response.content)
    if parsed is None:
        raise DirectoryError("directory_unavailable")
    return parsed


@dataclass
class InMemoryEmailDirectory:
    """Users by Keycloak id with (address, verified); raises `fail_with` when it is set."""

    users: dict[str, tuple[str, bool]] = field(default_factory=dict)
    fail_with: DirectoryError | None = None

    async def verified_address(self, keycloak_sub: str) -> EmailAddress | None:
        if self.fail_with is not None:
            raise self.fail_with
        entry = self.users.get(keycloak_sub)
        if entry is None or not entry[1]:
            return None
        return EmailAddress(entry[0])
