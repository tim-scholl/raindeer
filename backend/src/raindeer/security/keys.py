"""Per-user data keys (DEKs) and the master key that wraps them (ADR-0009).

A DEK lives in memory for one request or job. It never appears in logs, `repr()` or `str()`;
only `get_secret_value()` hands out the bytes, for the cipher and hash helpers in `crypto`.
"""

import base64
import binascii
import hmac
import secrets
from typing import TYPE_CHECKING, NamedTuple, NoReturn, Protocol, Self
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    from raindeer.config import Settings

KEY_BYTES = 32
_NONCE_BYTES = 12
_TAG_BYTES = 16
_WRAPPED_BYTES = _NONCE_BYTES + KEY_BYTES + _TAG_BYTES

_MASTER_KEY_FORMAT = "must be standard base64 of exactly 32 bytes (openssl rand -base64 32)"


class UnwrapError(Exception):
    """A wrapped DEK can't be unwrapped: tampered, another user's, or another master key."""


class UnknownKeyVersionError(UnwrapError):
    """The wrapped DEK names a master key version this provider doesn't hold."""


class MasterKeyMissingError(RuntimeError):
    """RAINDEER_MASTER_KEY is not set, so no data key can be wrapped or unwrapped."""


class DataKey:
    """One user's 32-byte data key."""

    __slots__ = ("_material",)

    def __init__(self, material: bytes) -> None:
        if len(material) != KEY_BYTES:
            raise ValueError(f"a data key is exactly {KEY_BYTES} bytes")
        self._material = bytes(material)

    def get_secret_value(self) -> bytes:
        return self._material

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DataKey):
            return NotImplemented
        return hmac.compare_digest(self._material, other._material)

    __hash__ = None  # type: ignore[assignment]  # keys don't go into sets or dict keys

    def __repr__(self) -> str:
        return "DataKey('**********')"

    def __reduce__(self) -> NoReturn:
        # Pickle and copy would write the raw bytes (job arguments, caches, subprocesses).
        raise TypeError("a DataKey can't be pickled or copied")


class WrappedDataKey(NamedTuple):
    """What `user_keys` stores: the DEK encrypted under master key `key_version`."""

    wrapped: bytes
    key_version: int


class KeyProvider(Protocol):
    """Wraps and unwraps DEKs under a master key. Dev: `EnvKeyProvider`; later a cloud KMS."""

    def wrap(self, dek: DataKey, user_id: UUID) -> WrappedDataKey: ...

    def unwrap(self, wrapped: bytes, key_version: int, user_id: UUID) -> DataKey: ...


def generate_data_key() -> DataKey:
    return DataKey(secrets.token_bytes(KEY_BYTES))


def decode_master_key(text: str) -> bytes:
    """Decode RAINDEER_MASTER_KEY. The error never contains the value."""
    try:
        key = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        # `from None` keeps the decoder's own message, which may quote the input, out of tracebacks.
        raise ValueError(_MASTER_KEY_FORMAT) from None
    if len(key) != KEY_BYTES:
        raise ValueError(_MASTER_KEY_FORMAT)
    return key


def _wrap_associated_data(user_id: UUID) -> bytes:
    # Binds a wrapped DEK to its user: a row copied to another user_id fails to unwrap.
    return f"raindeer/v1/user_keys/{user_id}".encode()


class EnvKeyProvider:
    """Dev key provider: one master key from RAINDEER_MASTER_KEY, key version 1.

    Wrapped format: 12-byte nonce, then the AES-256-GCM ciphertext of the DEK with its tag.
    """

    KEY_VERSION = 1

    __slots__ = ("_aead",)

    def __init__(self, master_key: bytes) -> None:
        if len(master_key) != KEY_BYTES:
            raise ValueError(f"the master key is exactly {KEY_BYTES} bytes")
        self._aead = AESGCM(master_key)

    @classmethod
    def from_settings(cls, settings: "Settings") -> Self:
        if settings.master_key is None:
            raise MasterKeyMissingError(
                "RAINDEER_MASTER_KEY is not set (ADR-0009; see infra/compose/.env.example)"
            )
        return cls(decode_master_key(settings.master_key.get_secret_value()))

    def wrap(self, dek: DataKey, user_id: UUID) -> WrappedDataKey:
        nonce = secrets.token_bytes(_NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, dek.get_secret_value(), _wrap_associated_data(user_id))
        return WrappedDataKey(nonce + sealed, self.KEY_VERSION)

    def unwrap(self, wrapped: bytes, key_version: int, user_id: UUID) -> DataKey:
        if key_version != self.KEY_VERSION:
            raise UnknownKeyVersionError(f"no master key with version {key_version}")
        if len(wrapped) != _WRAPPED_BYTES:
            raise UnwrapError("wrapped data key has the wrong length")
        nonce, sealed = wrapped[:_NONCE_BYTES], wrapped[_NONCE_BYTES:]
        try:
            material = self._aead.decrypt(nonce, sealed, _wrap_associated_data(user_id))
        except InvalidTag:
            raise UnwrapError("wrapped data key failed authentication") from None
        return DataKey(material)

    def __repr__(self) -> str:
        return f"EnvKeyProvider(key_version={self.KEY_VERSION})"
