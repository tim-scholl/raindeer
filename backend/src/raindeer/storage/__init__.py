"""Object storage for document files (ADR-0007, ADR-0015).

A `DocumentStore` keeps bytes under keys built from ids only: no file name, no content type.
It doesn't encrypt; callers store `FileCipher` output (`raindeer.security.crypto`).
"""

from typing import Protocol
from uuid import UUID


class StorageError(Exception):
    """An object store request failed."""


class ObjectNotFoundError(StorageError):
    """No object under the key."""


class StorageUnavailableError(StorageError):
    """The object store can't be reached or answers with a server error, after retries."""


def _require_uuids(**ids: object) -> None:
    # A string could carry "../" or another user's prefix into the key.
    for name, value in ids.items():
        if not isinstance(value, UUID):
            raise TypeError(f"{name} must be a UUID object")


def user_prefix(user_id: UUID) -> str:
    """The prefix of every object of one user; no other user's key starts with it."""
    _require_uuids(user_id=user_id)
    return f"users/{user_id}/"


def document_key(user_id: UUID, document_id: UUID) -> str:
    _require_uuids(user_id=user_id, document_id=document_id)
    return f"{user_prefix(user_id)}documents/{document_id}"


class DocumentStore(Protocol):
    """Stores one object per document. S3 in the app, `InMemoryDocumentStore` in tests."""

    async def put(self, user_id: UUID, document_id: UUID, data: bytes) -> None:
        """Stores or replaces the object."""
        ...

    async def get(self, user_id: UUID, document_id: UUID) -> bytes:
        """Raises `ObjectNotFoundError` when there is no object."""
        ...

    async def delete(self, user_id: UUID, document_id: UUID) -> None:
        """Removes the object; a missing object is not an error."""
        ...

    async def delete_user(self, user_id: UUID) -> int:
        """Removes every object of the user and returns how many there were."""
        ...
