"""Helpers for auth tests: a local RSA key, a stub JWKS endpoint and token builders.

The stub is a real HTTP server on 127.0.0.1, so PyJWT's JWKS client runs unchanged (cache,
refetch on an unknown `kid`, cooldown, connection errors).
"""

import base64
import hashlib
import hmac
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from raindeer.security.auth import TokenValidator

ISSUER = "http://issuer.test/realms/raindeer"
AUDIENCE = "raindeer-api"
KID = "test-kid-1"
# Sentinel claim values: the log tests check that none of them is ever written out.
SUB = "TEST-sub-7f3a9c"
OMIT = object()


def new_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def public_jwk(key: rsa.RSAPrivateKey, kid: str = KID) -> dict[str, Any]:
    jwk: dict[str, Any] = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**jwk, "kid": kid, "use": "sig", "alg": "RS256"}


def public_pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def claims(**overrides: Any) -> dict[str, Any]:
    """Access token claims as Keycloak issues them; `OMIT` drops a claim."""
    now = int(time.time())
    base: dict[str, Any] = {
        "iss": ISSUER,
        "aud": [AUDIENCE, "account"],
        "sub": SUB,
        "iat": now,
        "exp": now + 300,
        "typ": "Bearer",
    }
    base.update(overrides)
    return {name: value for name, value in base.items() if value is not OMIT}


def signed_token(key: rsa.RSAPrivateKey, kid: str | None = KID, **overrides: Any) -> str:
    headers = {} if kid is None else {"kid": kid}
    return jwt.encode(claims(**overrides), key, algorithm="RS256", headers=headers)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _segments(header: dict[str, Any], **overrides: Any) -> str:
    return f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims(**overrides)).encode())}"


def unsigned_token(**overrides: Any) -> str:
    """`alg: none` with an empty signature."""
    return _segments({"alg": "none", "typ": "JWT", "kid": KID}, **overrides) + "."


def hs256_token(secret: bytes, **overrides: Any) -> str:
    """HS256 keyed with `secret`; PyJWT refuses to build this with a PEM key, so by hand."""
    signing_input = _segments({"alg": "HS256", "typ": "JWT", "kid": KID}, **overrides)
    signature = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(signature)}"


@dataclass
class JwksStub:
    """What the stub endpoint serves, and how often it was asked."""

    url: str
    keys: list[dict[str, Any]] = field(default_factory=list)
    # Served instead of the key set when set, e.g. an HTML error page.
    body: bytes | None = None
    requests: int = 0


@contextmanager
def jwks_server(*keys: dict[str, Any]) -> Iterator[JwksStub]:
    stub = JwksStub(url="", keys=list(keys))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            stub.requests += 1
            body = stub.body if stub.body is not None else json.dumps({"keys": stub.keys}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host, port = server.server_address[:2]
    stub.url = f"http://{host!s}:{port}/realms/raindeer/protocol/openid-connect/certs"
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield stub
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def validator_for(url: str, *, cooldown: float = 30, retry_after: float = 5) -> TokenValidator:
    return TokenValidator(
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url=url,
        refetch_cooldown=cooldown,
        fetch_retry_after=retry_after,
    )
