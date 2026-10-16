"""Shared by the storage tests: the S3 store from the environment, skipped when unreachable."""

import pytest

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.storage import ObjectNotFoundError, StorageError, StorageUnavailableError
from raindeer.storage.s3 import S3DocumentStore

# Only the S3 settings matter here; the database URL is never used.
UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"


async def live_s3_store() -> S3DocumentStore:
    """The S3 store from the environment, or skip the test when it can't be reached."""
    settings = Settings(database_url=UNUSED_DATABASE_URL)
    if None in (settings.s3_endpoint, settings.s3_access_key, settings.s3_secret_key):
        pytest.skip("RAINDEER_S3_* is not set (see infra/compose/.env.example)")
    store = S3DocumentStore.from_settings(settings)
    try:
        await store.get(new_id(), new_id())
    except ObjectNotFoundError:
        pass
    except StorageUnavailableError:
        store.close()
        pytest.skip(f"SeaweedFS is not reachable at {settings.s3_endpoint} (just up)")
    except StorageError as error:
        store.close()
        # `just up` keeps a running container whose entrypoint predates the bucket.
        hint = " (docker compose restart seaweedfs)" if "NoSuchBucket" in str(error) else ""
        pytest.fail(f"SeaweedFS at {settings.s3_endpoint}: {error}{hint}")
    return store
