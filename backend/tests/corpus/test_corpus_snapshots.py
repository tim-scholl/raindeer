"""The corpus snapshot store: raw Finlex XML stored once under its hash, never overwritten
(task 5.2, ADR-0020). Contract tests run on the in-memory fake and on the dev SeaweedFS.

The S3 store (marker `seaweedfs`) is skipped when RAINDEER_S3_* isn't set or the gateway isn't
reachable (just up). Its test objects carry a fresh id in the body, so their keys are new, and
are deleted afterwards with a separate client: the store itself has no delete.
"""

import hashlib
from collections.abc import AsyncIterator, Iterator

import pytest

from raindeer.config import Settings
from raindeer.corpus.snapshots import (
    CorpusSnapshotStore,
    InMemoryCorpusSnapshotStore,
    S3CorpusSnapshotStore,
    Snapshot,
    SnapshotConflictError,
    snapshot_key,
)
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.storage import ObjectNotFoundError, StorageError, StorageUnavailableError
from raindeer.storage.s3 import StorageConfigMissingError, s3_client

UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def _xml() -> bytes:
    return f'<?xml version="1.0"?><akomaNtoso>TEST {new_id()}</akomaNtoso>'.encode()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def _live_s3_store(settings: Settings) -> S3CorpusSnapshotStore:
    if None in (settings.s3_endpoint, settings.s3_access_key, settings.s3_secret_key):
        pytest.skip("RAINDEER_S3_* is not set (see infra/compose/.env.example)")
    store = S3CorpusSnapshotStore.from_settings(settings)
    try:
        await store.get(snapshot_key("938/2014", Language.FIN, "20240836", EMPTY_SHA))
    except ObjectNotFoundError:
        pass
    except StorageUnavailableError:
        store.close()
        pytest.skip(f"SeaweedFS is not reachable at {settings.s3_endpoint} (just up)")
    except StorageError as error:
        store.close()
        # A running container whose entrypoint predates the `corpus` bucket.
        hint = " (docker compose restart seaweedfs)" if "NoSuchBucket" in str(error) else ""
        pytest.fail(f"SeaweedFS at {settings.s3_endpoint}: {error}{hint}")
    return store


class _Written:
    """Keys the S3 tests wrote, deleted after the test."""

    def __init__(self) -> None:
        self.keys: list[str] = []
        # Set by the `store` fixture for the S3 store; the fake needs no cleanup.
        self.on_s3 = False


@pytest.fixture
def written() -> Iterator[_Written]:
    record = _Written()
    yield record
    if not record.on_s3 or not record.keys:
        return
    settings = Settings(database_url=UNUSED_DATABASE_URL)
    client = s3_client(settings)
    try:
        for key in record.keys:
            client.delete_object(Bucket=settings.s3_corpus_bucket, Key=key)
    finally:
        client.close()


@pytest.fixture(params=["memory", pytest.param("s3", marks=pytest.mark.seaweedfs)])
async def store(
    request: pytest.FixtureRequest, written: _Written
) -> AsyncIterator[CorpusSnapshotStore]:
    """Each contract test runs against both stores."""
    if request.param == "memory":
        yield InMemoryCorpusSnapshotStore()
        return
    s3 = await _live_s3_store(Settings(database_url=UNUSED_DATABASE_URL))
    written.on_s3 = True
    yield s3
    s3.close()


async def _put(
    store: CorpusSnapshotStore, written: _Written, data: bytes, version: str = "20240836"
) -> Snapshot:
    snapshot = await store.put("938/2014", Language.FIN, version, data)
    written.keys.append(snapshot.key)
    return snapshot


# --- Keys -----------------------------------------------------------------------------------


def test_the_key_names_statute_language_version_and_hash() -> None:
    sha = _sha(b"x")
    assert snapshot_key("938/2014", Language.FIN, "20240836", sha) == (
        f"finlex/2014/938/fin@20240836/{sha}.xml"
    )
    assert snapshot_key("48/2026", Language.SWE, "", sha) == f"finlex/2026/48/swe@/{sha}.xml"


@pytest.mark.parametrize(
    ("statute_id", "version", "sha"),
    [
        ("938/2014", "2024083", _sha(b"x")),
        ("938/2014", "../x", _sha(b"x")),
        ("938/2014", "20240836", "ABC"),
        ("938/2014", "20240836", _sha(b"x").upper()),
        ("../2014", "20240836", _sha(b"x")),
    ],
)
def test_a_malformed_key_part_is_refused(statute_id: str, version: str, sha: str) -> None:
    with pytest.raises(ValueError):
        snapshot_key(statute_id, Language.FIN, version, sha)


# --- Contract (memory and S3) ---------------------------------------------------------------


async def test_a_snapshot_round_trips(store: CorpusSnapshotStore, written: _Written) -> None:
    data = _xml()
    snapshot = await _put(store, written, data)

    assert snapshot == Snapshot(
        key=snapshot_key("938/2014", Language.FIN, "20240836", _sha(data)),
        sha256=_sha(data),
        created=True,
    )
    assert await store.get(snapshot.key) == data


async def test_the_enacted_text_has_an_empty_version(
    store: CorpusSnapshotStore, written: _Written
) -> None:
    data = _xml()
    snapshot = await _put(store, written, data, version="")

    assert snapshot.key == f"finlex/2014/938/fin@/{_sha(data)}.xml"
    assert await store.get(snapshot.key) == data


async def test_the_same_body_again_writes_nothing(
    store: CorpusSnapshotStore, written: _Written
) -> None:
    data = _xml()
    first = await _put(store, written, data)
    second = await _put(store, written, data)

    assert first.created
    assert not second.created
    assert second.key == first.key
    assert await store.get(first.key) == data


async def test_a_new_body_gets_its_own_key(store: CorpusSnapshotStore, written: _Written) -> None:
    old, new = _xml(), _xml()
    first = await _put(store, written, old)
    second = await _put(store, written, new)

    assert second.created
    assert second.key != first.key
    assert await store.get(first.key) == old
    assert await store.get(second.key) == new


async def test_a_missing_snapshot_is_not_found(store: CorpusSnapshotStore) -> None:
    key = snapshot_key("938/2014", Language.FIN, "20240836", _sha(_xml()))
    with pytest.raises(ObjectNotFoundError):
        await store.get(key)


@pytest.mark.parametrize("key", ["users/x/documents/y", "finlex/2014/938/fin@20240836/abc.xml"])
async def test_get_refuses_a_key_that_is_not_a_snapshot_key(
    store: CorpusSnapshotStore, key: str
) -> None:
    with pytest.raises(ValueError):
        await store.get(key)


# --- Refusals (fake only: S3 can't be made to hold a wrong body through the store) -------------


async def test_a_different_body_under_an_existing_key_is_refused() -> None:
    store = InMemoryCorpusSnapshotStore()
    data = _xml()
    key = snapshot_key("938/2014", Language.FIN, "20240836", _sha(data))
    store.objects[key] = b"something else"

    with pytest.raises(SnapshotConflictError):
        await store.put("938/2014", Language.FIN, "20240836", data)
    assert store.objects[key] == b"something else"


async def test_get_refuses_a_body_that_does_not_match_its_hash() -> None:
    store = InMemoryCorpusSnapshotStore()
    key = snapshot_key("938/2014", Language.FIN, "20240836", _sha(_xml()))
    store.objects[key] = b"something else"

    with pytest.raises(SnapshotConflictError):
        await store.get(key)


# --- Settings -------------------------------------------------------------------------------


def test_the_s3_store_uses_the_corpus_bucket() -> None:
    settings = Settings(
        database_url=UNUSED_DATABASE_URL,
        s3_endpoint="http://127.0.0.1:1",
        s3_access_key="k",
        s3_secret_key="s",
        s3_corpus_bucket="corpus-test",
    )
    store = S3CorpusSnapshotStore.from_settings(settings)
    try:
        assert store.bucket == "corpus-test"
    finally:
        store.close()


def test_the_corpus_bucket_defaults_to_corpus() -> None:
    # The field's default: `just test` loads infra/compose/.env, which may set the variable.
    assert Settings.model_fields["s3_corpus_bucket"].default == "corpus"


def test_the_s3_store_needs_the_endpoint() -> None:
    settings = Settings(
        database_url=UNUSED_DATABASE_URL, s3_endpoint="", s3_access_key="k", s3_secret_key="s"
    )
    with pytest.raises(StorageConfigMissingError, match="RAINDEER_S3_ENDPOINT"):
        S3CorpusSnapshotStore.from_settings(settings)
