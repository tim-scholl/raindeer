"""In-memory `DocumentStore` for tests."""

from uuid import UUID

from raindeer.storage import ObjectNotFoundError, document_key, user_prefix


class InMemoryDocumentStore:
    """Keeps objects in a dict under the same keys as S3, so tests can inspect `objects`."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def put(self, user_id: UUID, document_id: UUID, data: bytes) -> None:
        self.objects[document_key(user_id, document_id)] = bytes(data)

    async def get(self, user_id: UUID, document_id: UUID) -> bytes:
        try:
            return self.objects[document_key(user_id, document_id)]
        except KeyError:
            raise ObjectNotFoundError("no object for this document") from None

    async def delete(self, user_id: UUID, document_id: UUID) -> None:
        self.objects.pop(document_key(user_id, document_id), None)

    async def delete_user(self, user_id: UUID) -> int:
        prefix = user_prefix(user_id)
        keys = [key for key in self.objects if key.startswith(prefix)]
        for key in keys:
            del self.objects[key]
        return len(keys)
