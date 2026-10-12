"""Field and file encryption and keyed hashes under one user's data key (ADR-0008, ADR-0009,
ADR-0015).

Stored format, for fields (`bytea`) and files (objects) alike: 1 format-version byte, 12-byte
nonce, AES-256-GCM ciphertext with its 16-byte tag. The associated data
`raindeer/v1/{table}/{column}/{row_id}/{user_id}` for fields and
`raindeer/v1/file/{document_id}/{user_id}` for files makes a ciphertext moved to another place
or user fail to decrypt.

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
_FILE_KEY_INFO = b"raindeer/file/v1"
_FILE_HASH_INFO = b"raindeer/file-hash/v1"


class DecryptionError(Exception):
    """A ciphertext is corrupt, tampered, moved to another place, or under another key."""


def _derive_key(dek: DataKey, info: bytes) -> bytes:
    # No salt: the DEK is already 32 uniformly random bytes (RFC 5869, section 3.1).
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=info).derive(dek.get_secret_value())


def _require_uuids(**ids: object) -> None:
    # A str id in another spelling would encrypt fine and then never decrypt; fail fast instead.
    for name, value in ids.items():
        if not isinstance(value, UUID):
            raise TypeError(f"{name} must be a UUID object")


def _seal(aead: AESGCM, plaintext: bytes, associated_data: bytes) -> bytes:
    nonce = secrets.token_bytes(_NONCE_BYTES)
    return bytes([FORMAT_V1]) + nonce + aead.encrypt(nonce, plaintext, associated_data)


def _open(aead: AESGCM, blob: bytes, associated_data: bytes, place: str) -> bytes:
    """Decrypts a `_seal` blob. `place` names it in errors; it never contains the blob."""
    if len(blob) < _MIN_BLOB_BYTES:
        raise DecryptionError("ciphertext is too short")
    if blob[0] != FORMAT_V1:
        raise DecryptionError(f"unknown ciphertext format version {blob[0]}")
    nonce, sealed = blob[1 : 1 + _NONCE_BYTES], blob[1 + _NONCE_BYTES :]
    try:
        return aead.decrypt(nonce, sealed, associated_data)
    except InvalidTag:
        raise DecryptionError(f"ciphertext failed authentication for {place}") from None


def _associated_data(table: str, column: str, row_id: UUID, user_id: UUID) -> bytes:
    _require_uuids(row_id=row_id, user_id=user_id)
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
        return _seal(self._aead, plaintext, associated_data)

    def decrypt(self, table: str, column: str, row_id: UUID, blob: bytes) -> bytes:
        associated_data = _associated_data(table, column, row_id, self._user_id)
        return _open(self._aead, blob, associated_data, f"{table}.{column}")

    def __repr__(self) -> str:
        return f"FieldCipher(user_id={self._user_id})"


class FileCipher:
    """Encrypts and decrypts stored document files for one user (ADR-0015).

    Whole files in memory: uploads are at most 20 MB. The object key is not bound, the
    document id is, so a file copied to another document or user fails to decrypt.
    """

    __slots__ = ("_aead", "_user_id")

    def __init__(self, dek: DataKey, user_id: UUID) -> None:
        self._aead = AESGCM(_derive_key(dek, _FILE_KEY_INFO))
        self._user_id = user_id

    @property
    def user_id(self) -> UUID:
        return self._user_id

    def _associated_data(self, document_id: UUID) -> bytes:
        _require_uuids(document_id=document_id, user_id=self._user_id)
        return f"raindeer/v1/file/{document_id}/{self._user_id}".encode()

    def encrypt(self, document_id: UUID, plaintext: bytes) -> bytes:
        return _seal(self._aead, plaintext, self._associated_data(document_id))

    def decrypt(self, document_id: UUID, blob: bytes) -> bytes:
        return _open(self._aead, blob, self._associated_data(document_id), "a document file")

    def __repr__(self) -> str:
        return f"FileCipher(user_id={self._user_id})"


def file_hash(dek: DataKey, data: bytes) -> str:
    """HMAC-SHA256 of a plaintext file as lowercase hex, for `documents.sha256` (ADR-0015).

    Detects duplicate uploads per user. Keyed, so the database can't confirm that a user holds
    a known file, and the same file hashes differently for every user.
    """
    hmac_key = _derive_key(dek, _FILE_HASH_INFO)
    return hmac.new(hmac_key, data, hashlib.sha256).hexdigest()


def event_payload_hash(dek: DataKey, canonical_payload: bytes) -> bytes:
    """HMAC-SHA256 of a command's canonical JSON input (ADR-0008).

    Keyed, not a plain hash, because inputs like a rent amount are easy to brute-force.
    The HMAC key is derived from the DEK, so the hash becomes meaningless once the DEK is gone.
    """
    hmac_key = _derive_key(dek, _EVENT_HASH_INFO)
    return hmac.new(hmac_key, canonical_payload, hashlib.sha256).digest()
