"""Bearer token validation (ADR-0010) against a locally generated key and a stub JWKS."""

import base64
import time

import pytest

from auth_support import (
    AUDIENCE,
    ISSUER,
    KID,
    OMIT,
    SUB,
    hs256_token,
    jwks_server,
    new_rsa_key,
    public_jwk,
    public_pem,
    signed_token,
    unsigned_token,
    validator_for,
)
from raindeer.api.app import create_app
from raindeer.config import Settings
from raindeer.security.auth import (
    AuthUnavailableError,
    InvalidTokenError,
    OidcIssuerMissingError,
    TokenClaims,
    TokenValidator,
)

KEY = new_rsa_key()
DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"


@pytest.fixture(autouse=True)
def no_oidc_settings_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # `just test` loads infra/compose/.env, which sets the dev realm's issuer.
    for name in ("RAINDEER_OIDC_ISSUER", "RAINDEER_OIDC_AUDIENCE", "RAINDEER_OIDC_JWKS_URL"):
        monkeypatch.delenv(name, raising=False)


def _rejected(validator: TokenValidator, token: str) -> str:
    with pytest.raises(InvalidTokenError) as error:
        validator.validate(token)
    return error.value.reason


def test_a_valid_token_gives_its_subject() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        assert validator_for(stub.url).validate(signed_token(KEY)) == TokenClaims(sub=SUB)


def test_a_single_string_audience_is_accepted() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        claims = validator_for(stub.url).validate(signed_token(KEY, aud=AUDIENCE))
    assert claims.sub == SUB


def test_keys_are_fetched_once_and_cached() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        validator = validator_for(stub.url)
        for _ in range(3):
            validator.validate(signed_token(KEY))
    assert stub.requests == 1


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"iss": "http://other.test/realms/raindeer"}, "issuer"),
        ({"aud": ["account"]}, "audience"),
        ({"aud": "raindeer-web"}, "audience"),
        ({"sub": OMIT}, "missing_claim"),
        ({"sub": ""}, "missing_claim"),
        ({"exp": OMIT}, "missing_claim"),
        ({"iss": OMIT}, "missing_claim"),
        ({"aud": OMIT}, "missing_claim"),
    ],
)
def test_claims_are_checked(overrides: dict[str, object], reason: str) -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        assert _rejected(validator_for(stub.url), signed_token(KEY, **overrides)) == reason


# Times are taken when the test runs, not at collection. 25 s in, 35 s out pins the 30 s leeway.
@pytest.mark.parametrize(
    ("claim", "offset", "reason"), [("exp", -35, "expired"), ("nbf", 35, "not_yet_valid")]
)
def test_times_beyond_the_leeway_are_rejected(claim: str, offset: int, reason: str) -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        token = signed_token(KEY, **{claim: int(time.time()) + offset})
        assert _rejected(validator_for(stub.url), token) == reason


@pytest.mark.parametrize(("claim", "offset"), [("exp", -25), ("nbf", 25)])
def test_times_within_the_leeway_are_accepted(claim: str, offset: int) -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        token = signed_token(KEY, **{claim: int(time.time()) + offset})
        assert validator_for(stub.url).validate(token).sub == SUB


def test_unknown_kids_dont_refetch_during_the_cooldown() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        validator = validator_for(stub.url)
        assert _rejected(validator, signed_token(KEY, kid="unknown-1")) == "unknown_key"
        # The first fetch starts PyJWT's 30 s cooldown, so the forced refetch waits too.
        assert _rejected(validator, signed_token(KEY, kid="unknown-2")) == "unknown_key"
    assert stub.requests == 1


def test_an_unknown_kid_refetches_after_the_cooldown() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        validator = validator_for(stub.url, cooldown=0)
        assert _rejected(validator, signed_token(KEY, kid="unknown")) == "unknown_key"
    assert stub.requests == 2


def test_a_rotated_key_is_picked_up_by_the_refetch() -> None:
    new_key = new_rsa_key()
    with jwks_server(public_jwk(KEY)) as stub:
        validator = validator_for(stub.url, cooldown=0)
        validator.validate(signed_token(KEY))
        stub.keys.append(public_jwk(new_key, kid="test-kid-2"))

        assert validator.validate(signed_token(new_key, kid="test-kid-2")).sub == SUB
    assert stub.requests == 2


def test_a_missing_kid_is_rejected_without_fetching_keys() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        assert _rejected(validator_for(stub.url), signed_token(KEY, kid=None)) == "header"
    assert stub.requests == 0


def test_a_signature_from_another_key_is_rejected() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        token = signed_token(new_rsa_key(), kid=KID)
        assert _rejected(validator_for(stub.url), token) == "signature"


def test_alg_none_is_rejected_without_fetching_keys() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        assert _rejected(validator_for(stub.url), unsigned_token()) == "algorithm"
    assert stub.requests == 0


def test_hs256_signed_with_the_public_key_is_rejected() -> None:
    # The classic algorithm confusion: the RSA public key used as an HMAC secret.
    with jwks_server(public_jwk(KEY)) as stub:
        token = hs256_token(public_pem(KEY))
        assert _rejected(validator_for(stub.url), token) == "algorithm"
    assert stub.requests == 0


@pytest.mark.parametrize("token", ["", "not-a-token", "a.b.c", "a.b"])
def test_malformed_tokens_are_rejected(token: str) -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        assert _rejected(validator_for(stub.url), token) == "malformed"


def _unavailable(validator: TokenValidator) -> str:
    with pytest.raises(AuthUnavailableError) as error:
        validator.validate(signed_token(KEY))
    return error.value.reason


def test_unreachable_keys_are_unavailable_not_invalid() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        url = stub.url
    # The server is closed now, so fetching the keys fails to connect.
    assert _unavailable(validator_for(url)) == "fetch_failed"


@pytest.mark.parametrize(
    "body", [b"<html>502 Bad Gateway</html>", b'[{"kid": "x"}]'], ids=["html", "array"]
)
def test_a_response_without_a_key_set_is_unavailable(body: bytes) -> None:
    with jwks_server() as stub:
        stub.body = body
        assert _unavailable(validator_for(stub.url)) == "fetch_failed"


@pytest.mark.parametrize(
    "keys",
    [
        [],
        [{"kty": "RSA", "kid": "broken"}],
        # Keycloak's own encryption key: PyJWT can't parse RSA-OAEP, so the set is empty.
        [{**public_jwk(KEY), "use": "enc", "alg": "RSA-OAEP"}],
        # These parse, but PyJWT only signs with `use: sig` (or none) and a `kid`.
        [{**public_jwk(KEY), "use": "enc"}],
        [{name: v for name, v in public_jwk(KEY).items() if name != "kid"}],
    ],
    ids=["empty", "unusable", "rsa-oaep", "encryption-use", "no-kid"],
)
def test_a_key_set_without_signing_keys_is_unavailable(keys: list[dict[str, object]]) -> None:
    with jwks_server(*keys) as stub:
        assert _unavailable(validator_for(stub.url)) == "no_signing_keys"


def test_after_a_failed_fetch_requests_fail_fast_until_retry_after() -> None:
    with jwks_server() as stub:
        stub.body = b"<html>502 Bad Gateway</html>"
        validator = validator_for(stub.url, retry_after=60)
        assert _unavailable(validator) == "fetch_failed"
        # The realm answers again, but the validator doesn't ask until retry_after has passed.
        stub.body = None
        stub.keys = [public_jwk(KEY)]
        assert _unavailable(validator) == "retry_later"
    assert stub.requests == 1


def test_a_fetch_is_retried_once_retry_after_has_passed() -> None:
    with jwks_server() as stub:
        stub.body = b"<html>502 Bad Gateway</html>"
        validator = validator_for(stub.url, retry_after=0)
        assert _unavailable(validator) == "fetch_failed"
        stub.body = None
        stub.keys = [public_jwk(KEY)]
        assert validator.validate(signed_token(KEY)).sub == SUB
    assert stub.requests == 2


def test_rejections_carry_no_token_or_claim_values() -> None:
    with jwks_server(public_jwk(KEY)) as stub:
        validator = validator_for(stub.url)
        token = signed_token(KEY, iss="http://TEST-iss-sentinel.test", exp=int(time.time()) - 99)
        with pytest.raises(InvalidTokenError) as error:
            validator.validate(token)
    text = f"{error.value!s} {error.value!r} {error.value.args}"
    for value in (token, SUB, "TEST-iss-sentinel", ISSUER):
        assert value not in text
    # Nothing chains back to PyJWT's exception, whose message may quote a claim.
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_from_settings_derives_keycloaks_jwks_url() -> None:
    settings = Settings(database_url=DATABASE_URL, oidc_issuer=ISSUER)
    validator = TokenValidator.from_settings(settings)
    assert validator.jwks_url == ISSUER + "/protocol/openid-connect/certs"


def test_from_settings_takes_an_explicit_jwks_url() -> None:
    url = "http://keycloak:8080/realms/raindeer/protocol/openid-connect/certs"
    settings = Settings(database_url=DATABASE_URL, oidc_issuer=ISSUER, oidc_jwks_url=url)
    assert TokenValidator.from_settings(settings).jwks_url == url


def test_an_issuer_with_a_trailing_slash_is_refused() -> None:
    # Keycloak's `iss` has none, so every token would fail the issuer check.
    with pytest.raises(ValueError, match="trailing slash"):
        Settings(database_url=DATABASE_URL, oidc_issuer=ISSUER + "/")


def test_from_settings_requires_the_issuer() -> None:
    with pytest.raises(OidcIssuerMissingError) as error:
        TokenValidator.from_settings(Settings(database_url=DATABASE_URL))
    assert "RAINDEER_OIDC_ISSUER" in str(error.value)


def test_empty_oidc_settings_mean_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("RAINDEER_OIDC_ISSUER", "")
    monkeypatch.setenv("RAINDEER_OIDC_JWKS_URL", "")
    settings = Settings()  # type: ignore[call-arg]  # values come from the environment
    assert (settings.oidc_issuer, settings.oidc_jwks_url) == (None, None)
    assert settings.oidc_audience == "raindeer-api"


def test_api_refuses_to_start_without_the_issuer() -> None:
    master_key = base64.b64encode(bytes(32)).decode()
    with pytest.raises(OidcIssuerMissingError):
        create_app(Settings(database_url=DATABASE_URL, master_key=master_key))
