"""`DocumentStore` on S3 (SeaweedFS locally, ADR-0007) with boto3 (ADR-0015).

boto3 is synchronous and untyped: every call runs in a worker thread, and the untyped values stay
inside this module. A boto3 client is thread-safe; one per store is shared by all calls.
Path-style addressing, because SeaweedFS serves buckets under the path, not as subdomains.
"""

import asyncio
from collections.abc import Callable
from typing import Any, Self
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, HTTPClientError
from botocore.exceptions import ConnectionError as BotoConnectionError

from raindeer.config import Settings
from raindeer.storage import (
    ObjectNotFoundError,
    StorageError,
    StorageUnavailableError,
    document_key,
    user_prefix,
)

_NOT_FOUND_CODES = frozenset({"NoSuchKey", "404"})
# S3's limit for one ListObjectsV2 page and one DeleteObjects request.
_MAX_PAGE_SIZE = 1000


class StorageConfigMissingError(RuntimeError):
    """RAINDEER_S3_* is incomplete, so no S3 store can be built."""


def translate_error(error: Exception) -> StorageError:
    """Maps a boto3 error to the store's errors. Messages carry codes and ids, never contents."""
    if isinstance(error, ClientError):
        code = str(error.response.get("Error", {}).get("Code", ""))
        status = int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
        if code in _NOT_FOUND_CODES:
            return ObjectNotFoundError("no object for this document")
        if status >= 500:
            return StorageUnavailableError(f"object store answered {status} {code}")
        return StorageError(f"object store refused the request: {status} {code}")
    if isinstance(error, BotoConnectionError | HTTPClientError):
        return StorageUnavailableError(f"object store is not reachable: {type(error).__name__}")
    return StorageError(f"object store request failed: {type(error).__name__}")


def s3_client(settings: Settings) -> Any:
    """A boto3 S3 client from RAINDEER_S3_*, shared by the document and corpus stores."""
    if settings.s3_endpoint is None:
        raise StorageConfigMissingError(
            "RAINDEER_S3_ENDPOINT is not set (ADR-0007; see infra/compose/.env.example)"
        )
    if settings.s3_access_key is None or settings.s3_secret_key is None:
        raise StorageConfigMissingError(
            "RAINDEER_S3_ACCESS_KEY and RAINDEER_S3_SECRET_KEY must both be set "
            "(ADR-0007; see infra/compose/.env.example)"
        )
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
        region_name=settings.s3_region,
        config=Config(
            s3={"addressing_style": "path"},
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=60,
            retries={"mode": "standard", "max_attempts": 3},
        ),
    )


class S3DocumentStore:
    """One bucket, objects under `users/{user_id}/documents/{document_id}`."""

    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket
        # Keys per list and delete request in `delete_user`; tests lower it to cover paging.
        self.page_size = _MAX_PAGE_SIZE

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(s3_client(settings), settings.s3_bucket)

    async def _call(self, method: Callable[..., Any], **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(method, Bucket=self._bucket, **kwargs)
        except (ClientError, BotoCoreError) as error:
            raise translate_error(error) from error

    async def put(self, user_id: UUID, document_id: UUID, data: bytes) -> None:
        key = document_key(user_id, document_id)
        await self._call(self._client.put_object, Key=key, Body=data)

    async def get(self, user_id: UUID, document_id: UUID) -> bytes:
        key = document_key(user_id, document_id)
        response = await self._call(self._client.get_object, Key=key)
        body = response["Body"]
        try:
            return bytes(await asyncio.to_thread(body.read))
        except BotoCoreError as error:
            raise translate_error(error) from error
        finally:
            body.close()

    async def delete(self, user_id: UUID, document_id: UUID) -> None:
        # S3 answers 204 for a missing key, so a repeated delete succeeds.
        key = document_key(user_id, document_id)
        await self._call(self._client.delete_object, Key=key)

    async def delete_user(self, user_id: UUID) -> int:
        prefix = user_prefix(user_id)
        deleted = 0
        previous: set[str] = set()
        # Always list from the start: the keys of the previous page are gone by then, so no
        # continuation token is needed and a failed batch can't be skipped over.
        while True:
            listing = await self._call(
                self._client.list_objects_v2, Prefix=prefix, MaxKeys=self.page_size
            )
            keys = [str(item["Key"]) for item in listing.get("Contents", [])]
            if not keys:
                return deleted
            # A store that reports keys deleted but still lists them would loop forever.
            if previous.intersection(keys):
                raise StorageError("object store still lists objects it reported as deleted")
            previous = set(keys)
            response = await self._call(
                self._client.delete_objects,
                Delete={"Objects": [{"Key": key} for key in keys], "Quiet": True},
            )
            errors = response.get("Errors", [])
            if errors:
                codes = sorted({str(error.get("Code", "")) for error in errors})
                raise StorageError(f"{len(errors)} objects were not deleted: {', '.join(codes)}")
            deleted += len(keys)

    def close(self) -> None:
        """Closes the client's connection pool."""
        self._client.close()
