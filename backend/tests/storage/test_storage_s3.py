"""S3 store configuration and error mapping, without SeaweedFS (stub client, closed port)."""

from typing import Any

import pytest
from botocore.exceptions import ClientError
from storage_support import UNUSED_DATABASE_URL

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.storage import ObjectNotFoundError, StorageError, StorageUnavailableError
from raindeer.storage.s3 import S3DocumentStore, StorageConfigMissingError

SECRET = "SENTINEL-S3-SECRET-0123456789"


def _settings(**values: Any) -> Settings:
    # Explicit values, because `just test` loads RAINDEER_S3_* from infra/compose/.env.
    defaults = {"s3_endpoint": "http://127.0.0.1:1", "s3_access_key": "k", "s3_secret_key": SECRET}
    return Settings(database_url=UNUSED_DATABASE_URL, **{**defaults, **values})


def _client_error(code: str, status: int) -> ClientError:
    response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}
    return ClientError(response, "GetObject")  # type: ignore[arg-type]


class _StubClient:
    """Answers each S3 method with a fixed value, or raises it when it's an exception."""

    def __init__(self, **answers: Any) -> None:
        self.answers = answers

    def __getattr__(self, name: str) -> Any:
        answer = self.answers[name]

        def call(**kwargs: Any) -> Any:
            if isinstance(answer, Exception):
                raise answer
            return answer

        return call


@pytest.mark.parametrize(
    ("values", "missing"),
    [
        ({"s3_endpoint": ""}, "RAINDEER_S3_ENDPOINT"),
        ({"s3_access_key": ""}, "RAINDEER_S3_ACCESS_KEY"),
        ({"s3_secret_key": ""}, "RAINDEER_S3_SECRET_KEY"),
    ],
)
def test_from_settings_needs_endpoint_and_keys(values: dict[str, str], missing: str) -> None:
    with pytest.raises(StorageConfigMissingError, match=missing):
        S3DocumentStore.from_settings(_settings(**values))


def test_settings_hide_the_secret_key() -> None:
    settings = _settings()
    assert SECRET not in repr(settings)
    assert SECRET not in str(settings)


async def test_an_unreachable_endpoint_is_unavailable_without_the_secret() -> None:
    store = S3DocumentStore.from_settings(_settings())
    try:
        with pytest.raises(StorageUnavailableError) as error:
            await store.get(new_id(), new_id())
    finally:
        store.close()
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (_client_error("NoSuchKey", 404), ObjectNotFoundError),
        (_client_error("InternalError", 500), StorageUnavailableError),
        (_client_error("SlowDown", 503), StorageUnavailableError),
    ],
)
async def test_client_errors_map_to_store_errors(
    raised: ClientError, expected: type[StorageError]
) -> None:
    store = S3DocumentStore(_StubClient(get_object=raised), "documents")
    with pytest.raises(expected):
        await store.get(new_id(), new_id())


@pytest.mark.parametrize(("code", "status"), [("AccessDenied", 403), ("NoSuchBucket", 404)])
async def test_a_refused_request_is_neither_missing_nor_unavailable(code: str, status: int) -> None:
    # A missing bucket or wrong permissions must not read as "no such document".
    store = S3DocumentStore(_StubClient(get_object=_client_error(code, status)), "documents")
    with pytest.raises(StorageError) as error:
        await store.get(new_id(), new_id())
    assert type(error.value) is StorageError
    assert code in str(error.value)


async def test_delete_user_raises_when_objects_were_not_deleted() -> None:
    user_id = new_id()
    listing = {"Contents": [{"Key": f"users/{user_id}/documents/{new_id()}"}]}
    errors = {"Errors": [{"Key": "k", "Code": "AccessDenied", "Message": "TEST"}]}
    store = S3DocumentStore(
        _StubClient(list_objects_v2=listing, delete_objects=errors), "documents"
    )
    with pytest.raises(StorageError, match="1 objects were not deleted: AccessDenied"):
        await store.delete_user(user_id)


async def test_delete_user_stops_when_deleted_objects_are_still_listed() -> None:
    user_id = new_id()
    listing = {"Contents": [{"Key": f"users/{user_id}/documents/{new_id()}"}]}
    store = S3DocumentStore(_StubClient(list_objects_v2=listing, delete_objects={}), "documents")
    with pytest.raises(StorageError, match="still lists objects"):
        await store.delete_user(user_id)
