"""Against the dev SeaweedFS: a stored document holds no plaintext, its key no name (ADR-0015).

Reads the bucket with its own boto3 client, not through the store, so nothing in the store
can hide what is actually stored. Skipped when SeaweedFS isn't reachable (marker `seaweedfs`).
"""

from typing import Any

import boto3
import pytest
from botocore.config import Config
from storage_support import UNUSED_DATABASE_URL, live_s3_store

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.security.crypto import FileCipher
from raindeer.security.keys import generate_data_key
from raindeer.storage import document_key, user_prefix

pytestmark = pytest.mark.seaweedfs

SENTINEL = b"SENTINEL-TEST-7f3c Aino Testi 010190-900P FI00 1234 5600 0007 85"


def _raw_client(settings: Settings) -> Any:
    assert settings.s3_access_key is not None and settings.s3_secret_key is not None
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
        region_name=settings.s3_region,
        config=Config(s3={"addressing_style": "path"}),
    )


async def test_stored_object_holds_no_plaintext_and_its_key_no_name() -> None:
    store = await live_s3_store()
    settings = Settings(database_url=UNUSED_DATABASE_URL)
    raw = _raw_client(settings)
    user_id, document_id = new_id(), new_id()
    cipher = FileCipher(generate_data_key(), user_id)
    plaintext = b"%PDF-1.7\n" + SENTINEL * 50 + b"\n%%EOF"
    try:
        await store.put(user_id, document_id, cipher.encrypt(document_id, plaintext))

        listing = raw.list_objects_v2(Bucket=settings.s3_bucket, Prefix=user_prefix(user_id))
        keys = [item["Key"] for item in listing.get("Contents", [])]
        assert keys == [document_key(user_id, document_id)]
        assert keys[0] == f"users/{user_id}/documents/{document_id}"

        stored = raw.get_object(Bucket=settings.s3_bucket, Key=keys[0])
        body = stored["Body"].read()
        assert SENTINEL not in body
        assert b"SENTINEL" not in body
        assert b"%PDF" not in body
        # Nothing beside the key either: no user metadata that could carry a file name.
        assert stored.get("Metadata", {}) == {}

        assert cipher.decrypt(document_id, await store.get(user_id, document_id)) == plaintext
        assert await store.delete_user(user_id) == 1
        listing = raw.list_objects_v2(Bucket=settings.s3_bucket, Prefix=user_prefix(user_id))
        assert listing.get("KeyCount", 0) == 0
    finally:
        await store.delete_user(user_id)
        store.close()
        raw.close()
