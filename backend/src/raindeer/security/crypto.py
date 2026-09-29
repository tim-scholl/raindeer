"""Field encryption and event payload hashes under one user's data key (ADR-0008, ADR-0009).

Stored field format (`bytea`): 1 format-version byte, 12-byte nonce, AES-256-GCM ciphertext
with its 16-byte tag. The associated data `raindeer/v1/{table}/{column}/{row_id}/{user_id}`
makes a ciphertext copied to another row, column, table or user fail to decrypt.

The DEK is never used directly: each purpose gets its own key via HKDF-SHA256 with its own
info label (ADR-0009 amendment of 2026-09-29).
"""

import hashlib
import hmac
import re
import secrets
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from raindeer.security.keys import DataKey

FORMAT_V1 = 0x01
_NONCE_BYTES = 12
_TAG_BYTES = 16
_MIN_BLOB_BYTES = 1 + _NONCE_BYTES + _TAG_BYTES

# Table and column names can't contain "/", so the associated data parses one way only.
_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")

_FIELD_KEY_INFO = b"raindeer/field/v1"
_EVENT_HASH_INFO = b"raindeer/event-hash/v1"


class DecryptionError(Exception):
    """A field ciphertext is corrupt, tampered, moved to another place, or under another key."""


def _derive_key(dek: DataKey, info: bytes) -> bytes:
    # No salt: the DEK is already 32 uniformly random bytes (RFC 5869, section 3.1).
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=info).derive(dek.get_secret_value())


def _associated_data(table: str, column: str, row_id: UUID, user_id: UUID) -> bytes:
    # A str id in another spelling would encrypt fine and then never decrypt; fail fast instead.
    if not isinstance(row_id, UUID) or not isinstance(user_id, UUID):
        raise TypeError("row_id and user_id must be UUID objects")
    for name in (table, column):
        if not _IDENTIFIER.fullmatch(name):
            raise ValueError(f"not a lowercase table or column name: {name!r}")
    return f"raindeer/v1/{table}/{column}/{row_id}/{user_id}".encode()


class FieldCipher:
    """Encrypts and decrypts † columns for one user. Built once per request or job."""

    __slots__ = ("_aead", "_user_id")

    def __init__(self, dek: DataKey, user_id: UUID) -> None:
        self._aead = AESGCM(_derive_key(dek, _FIELD_KEY_INFO))
        self._user_id = user_id

    @property
    def user_id(self) -> UUID:
        return self._user_id

    def encrypt(self, table: str, column: str, row_id: UUID, plaintext: bytes) -> bytes:
        associated_data = _associated_data(table, column, row_id, self._user_id)
        nonce = secrets.token_bytes(_NONCE_BYTES)
        return bytes([FORMAT_V1]) + nonce + self._aead.encrypt(nonce, plaintext, associated_data)

    def decrypt(self, table: str, column: str, row_id: UUID, blob: bytes) -> bytes:
        associated_data = _associated_data(table, column, row_id, self._user_id)
        if len(blob) < _MIN_BLOB_BYTES:
            raise DecryptionError("ciphertext is too short")
        if blob[0] != FORMAT_V1:
            raise DecryptionError(f"unknown ciphertext format version {blob[0]}")
        nonce, sealed = blob[1 : 1 + _NONCE_BYTES], blob[1 + _NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, sealed, associated_data)
        except InvalidTag:
            raise DecryptionError(
                f"ciphertext failed authentication for {table}.{column}"
            ) from None

    def __repr__(self) -> str:
        return f"FieldCipher(user_id={self._user_id})"


def event_payload_hash(dek: DataKey, canonical_payload: bytes) -> bytes:
    """HMAC-SHA256 of a command's canonical JSON input (ADR-0008).

    Keyed, not a plain hash, because inputs like a rent amount are easy to brute-force.
    The HMAC key is derived from the DEK, so the hash becomes meaningless once the DEK is gone.
    """
    hmac_key = _derive_key(dek, _EVENT_HASH_INFO)
    return hmac.new(hmac_key, canonical_payload, hashlib.sha256).digest()
