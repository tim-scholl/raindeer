"""Raw Finlex XML, stored once before parsing: the audit trail of what Finlex said (ADR-0020).

Keys are `finlex/{year}/{number}/{lang}@{version}/{sha256}.xml`, so a changed text gets a new key
and nothing is overwritten. `put` writes only when the key is free; a stored body that differs
from the one put, or doesn't match its key's hash, is refused. Public data, not encrypted.
S3 in the app (the `corpus` bucket), `InMemoryCorpusSnapshotStore` in tests and the embedding
recording (task 5.9), which stores nothing.
"""

import asyncio
import hashlib
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, Self

from botocore.exceptions import BotoCoreError, ClientError

from raindeer.config import Settings
from raindeer.domain.corpus import Language, StatuteId, statute_year_number
from raindeer.storage import ObjectNotFoundError, StorageError
from raindeer.storage.s3 import s3_client, translate_error

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^(\d{8})?$")
_KEY = re.compile(r"^finlex/\d{4}/[1-9]\d*/(?:fin|swe)@(?:\d{8})?/([0-9a-f]{64})\.xml$")


class SnapshotConflictError(StorageError):
    """A stored snapshot differs from the body put under its key, or from its key's hash."""


@dataclass(frozen=True)
class Snapshot:
    key: str
    sha256: str
    # False when the same body was already stored.
    created: bool


def snapshot_key(statute_id: StatuteId, language: Language, version: str, sha256: str) -> str:
    """`finlex/2014/938/fin@20240836/{sha256}.xml`; `version` is "" for the enacted text."""
    year, number = statute_year_number(statute_id)
    if _VERSION.fullmatch(version) is None:
        raise ValueError(f"not a consolidated version (yyyynnnn or empty): {version!r}")
    if _SHA256.fullmatch(sha256) is None:
        raise ValueError("not a lowercase hex SHA-256")
    return f"finlex/{year}/{number}/{Language(language)}@{version}/{sha256}.xml"


def _hash_of_key(key: str) -> str:
    match = _KEY.fullmatch(key)
    if match is None:
        raise ValueError("not a corpus snapshot key")
    return match[1]


class CorpusSnapshotStore(Protocol):
    async def put(
        self, statute_id: StatuteId, language: Language, version: str, data: bytes
    ) -> Snapshot:
        """Stores the body unless the same body is already stored under its key."""
        ...

    async def get(self, key: str) -> bytes:
        """Raises `ObjectNotFoundError` when there is no snapshot under the key."""
        ...


class _WriteOnceStore(ABC):
    """`put` and `get` over a store's `_read` (None when absent) and `_write`."""

    @abstractmethod
    async def _read(self, key: str) -> bytes | None: ...

    @abstractmethod
    async def _write(self, key: str, data: bytes) -> None: ...

    async def put(
        self, statute_id: StatuteId, language: Language, version: str, data: bytes
    ) -> Snapshot:
        sha256 = hashlib.sha256(data).hexdigest()
        key = snapshot_key(statute_id, language, version, sha256)
        # Read, then write: two writers could race, but the corpus is synced by one command.
        stored = await self._read(key)
        if stored is None:
            await self._write(key, data)
            return Snapshot(key=key, sha256=sha256, created=True)
        if stored != data:
            raise SnapshotConflictError(f"a different body is stored under {key}")
        return Snapshot(key=key, sha256=sha256, created=False)

    async def get(self, key: str) -> bytes:
        expected = _hash_of_key(key)
        stored = await self._read(key)
        if stored is None:
            raise ObjectNotFoundError("no snapshot under this key")
        if hashlib.sha256(stored).hexdigest() != expected:
            raise SnapshotConflictError(f"the snapshot under {key} does not match its hash")
        return stored


class InMemoryCorpusSnapshotStore(_WriteOnceStore):
    """Keeps snapshots in a dict under the same keys as S3, so tests can inspect `objects`."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def _read(self, key: str) -> bytes | None:
        return self.objects.get(key)

    async def _write(self, key: str, data: bytes) -> None:
        self.objects[key] = bytes(data)


class S3CorpusSnapshotStore(_WriteOnceStore):
    """The `corpus` bucket, with the document store's client setup (`raindeer.storage.s3`)."""

    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(s3_client(settings), settings.s3_corpus_bucket)

    async def _call(self, method: Callable[..., Any], **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(method, Bucket=self.bucket, **kwargs)
        except (ClientError, BotoCoreError) as error:
            raise translate_error(error) from error

    async def _read(self, key: str) -> bytes | None:
        try:
            response = await self._call(self._client.get_object, Key=key)
        except ObjectNotFoundError:
            return None
        body = response["Body"]
        try:
            return bytes(await asyncio.to_thread(body.read))
        except BotoCoreError as error:
            raise translate_error(error) from error
        finally:
            body.close()

    async def _write(self, key: str, data: bytes) -> None:
        await self._call(self._client.put_object, Key=key, Body=data, ContentType="application/xml")

    def close(self) -> None:
        """Closes the client's connection pool."""
        self._client.close()
