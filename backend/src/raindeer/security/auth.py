"""Bearer token validation (ADR-0010): RS256 access tokens issued by the Keycloak realm.

`TokenValidator.validate` blocks while it fetches the realm's keys, so the API runs it in a
worker thread. Rejections carry a fixed reason code and never chain PyJWT's exception, whose
message can quote claim values: tokens and claims must never reach a log (ADR-0010).
"""

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

import jwt

if TYPE_CHECKING:
    from raindeer.config import Settings

ALGORITHM = "RS256"
LEEWAY_SECONDS = 30
REQUIRED_CLAIMS = ("exp", "iss", "aud", "sub")
# Keycloak's JWKS path under the issuer.
_CERTS_PATH = "/protocol/openid-connect/certs"
_KEY_FETCH_TIMEOUT_SECONDS = 5
_FETCH_RETRY_AFTER_SECONDS = 5

# Most specific first: several of these share base classes.
_REASONS: tuple[tuple[type[jwt.PyJWTError], str], ...] = (
    (jwt.ExpiredSignatureError, "expired"),
    (jwt.ImmatureSignatureError, "not_yet_valid"),
    (jwt.InvalidIssuerError, "issuer"),
    (jwt.InvalidAudienceError, "audience"),
    (jwt.MissingRequiredClaimError, "missing_claim"),
    (jwt.InvalidSignatureError, "signature"),
)


class InvalidTokenError(Exception):
    """The token is not acceptable (401). `reason` is a fixed code and safe to log."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AuthUnavailableError(Exception):
    """The realm's signing keys are unavailable (503): not the caller's fault.

    `reason` is `fetch_failed`, `retry_later` or `no_signing_keys`, safe to log.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class OidcIssuerMissingError(RuntimeError):
    """RAINDEER_OIDC_ISSUER is not set, so no token can be validated."""


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """The only claim the API uses; nothing else from the token is kept (ADR-0010)."""

    sub: str


class _FetchFailed(jwt.PyJWKClientConnectionError):
    """The realm didn't answer, or answered with something that isn't a key set."""


class _RetryLater(jwt.PyJWKClientConnectionError):
    """A fetch failed less than `retry_after` seconds ago, so this one wasn't tried."""


class _RealmKeys(jwt.PyJWKClient):
    """PyJWT's JWKS client that pauses fetching for `retry_after` seconds after a failure.

    PyJWT fetches under a lock and caches nothing when a fetch fails, so while Keycloak doesn't
    answer every request would otherwise wait out the timeout in turn and retry the fetch.
    """

    def __init__(
        self, uri: str, *, timeout: float, cooldown_duration: float, retry_after: float
    ) -> None:
        super().__init__(uri, timeout=timeout, cooldown_duration=cooldown_duration)
        self._retry_after = retry_after
        self._failed_at: float | None = None

    def fetch_data(self) -> Any:
        failed_at = self._failed_at
        if failed_at is not None and time.monotonic() - failed_at < self._retry_after:
            raise _RetryLater
        try:
            data = super().fetch_data()
        except jwt.PyJWKSetError:
            # Parsed for the cache: a JSON object without one usable key.
            self._failed_at = time.monotonic()
            raise
        except (jwt.PyJWKClientError, ValueError):
            # ValueError: a body that isn't JSON (e.g. a proxy's error page); PyJWT lets it out.
            self._failed_at = time.monotonic()
            raise _FetchFailed from None
        self._failed_at = None
        return data


class TokenValidator:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_url: str,
        refetch_cooldown: float = 30,
        fetch_retry_after: float = _FETCH_RETRY_AFTER_SECONDS,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        # Caches the key set for 5 minutes; an unknown `kid` forces one refetch, at most once
        # per `refetch_cooldown` seconds, so forged key ids can't make us hammer Keycloak.
        self._jwks = _RealmKeys(
            jwks_url,
            timeout=_KEY_FETCH_TIMEOUT_SECONDS,
            cooldown_duration=refetch_cooldown,
            retry_after=fetch_retry_after,
        )

    @classmethod
    def from_settings(cls, settings: "Settings") -> Self:
        if settings.oidc_issuer is None:
            raise OidcIssuerMissingError(
                "RAINDEER_OIDC_ISSUER is not set (ADR-0010; see infra/compose/.env.example)"
            )
        jwks_url = settings.oidc_jwks_url or settings.oidc_issuer + _CERTS_PATH
        return cls(issuer=settings.oidc_issuer, audience=settings.oidc_audience, jwks_url=jwks_url)

    @property
    def jwks_url(self) -> str:
        return self._jwks.uri

    def validate(self, token: str) -> TokenClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise InvalidTokenError("malformed") from None
        # Checked before any key lookup, so `none` and HMAC tokens never reach the JWKS.
        if header.get("alg") != ALGORITHM:
            raise InvalidTokenError("algorithm")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise InvalidTokenError("header")

        try:
            claims = jwt.decode(
                token,
                self._signing_key(kid),
                algorithms=[ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
                leeway=LEEWAY_SECONDS,
                options={"require": list(REQUIRED_CLAIMS)},
            )
        except jwt.PyJWTError as error:
            raise InvalidTokenError(_reason(error)) from None

        sub = claims["sub"]
        if not isinstance(sub, str) or not sub:
            raise InvalidTokenError("missing_claim")
        return TokenClaims(sub=sub)

    def _signing_key(self, kid: str) -> Any:
        try:
            # A realm without a usable signing key is a server problem (503), not an unknown kid.
            self._jwks.get_signing_keys()
        except jwt.PyJWKClientConnectionError as error:
            raise AuthUnavailableError(_fetch_reason(error)) from None
        except (jwt.PyJWKClientError, jwt.PyJWKSetError):
            raise AuthUnavailableError("no_signing_keys") from None
        try:
            return self._jwks.get_signing_key(kid).key
        except jwt.PyJWKClientConnectionError as error:
            # The refetch for an unknown kid failed.
            raise AuthUnavailableError(_fetch_reason(error)) from None
        except jwt.PyJWKSetError:
            raise AuthUnavailableError("no_signing_keys") from None
        except jwt.PyJWKClientError:
            raise InvalidTokenError("unknown_key") from None


def _fetch_reason(error: jwt.PyJWKClientConnectionError) -> str:
    return "retry_later" if isinstance(error, _RetryLater) else "fetch_failed"


def _reason(error: jwt.PyJWTError) -> str:
    for error_type, reason in _REASONS:
        if isinstance(error, error_type):
            return reason
    return "invalid"
