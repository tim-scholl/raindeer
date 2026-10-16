"""The DocumentStore contract (ADR-0015), run against the in-memory fake and S3 (SeaweedFS)."""

import uuid
from collections.abc import Callable
from uuid import UUID

import pytest

from raindeer.domain.ids import new_id
from raindeer.storage import DocumentStore, ObjectNotFoundError, document_key, user_prefix
from raindeer.storage.s3 import S3DocumentStore

DATA = b"\x01TEST ciphertext stand-in \x00\xff"

UserFactory = Callable[[], UUID]


async def test_put_then_get_returns_the_same_bytes(
    store: DocumentStore, new_user: UserFactory
) -> None:
    user_id, document_id = new_user(), new_id()
    await store.put(user_id, document_id, DATA)
    assert await store.get(user_id, document_id) == DATA


async def test_empty_object_round_trips(store: DocumentStore, new_user: UserFactory) -> None:
    user_id, document_id = new_user(), new_id()
    await store.put(user_id, document_id, b"")
    assert await store.get(user_id, document_id) == b""


async def test_get_of_a_missing_object_raises(store: DocumentStore, new_user: UserFactory) -> None:
    with pytest.raises(ObjectNotFoundError):
        await store.get(new_user(), new_id())


async def test_an_object_is_not_found_under_another_user(
    store: DocumentStore, new_user: UserFactory
) -> None:
    owner, other, document_id = new_user(), new_user(), new_id()
    await store.put(owner, document_id, DATA)
    with pytest.raises(ObjectNotFoundError):
        await store.get(other, document_id)


async def test_delete_removes_the_object_and_can_repeat(
    store: DocumentStore, new_user: UserFactory
) -> None:
    user_id, document_id = new_user(), new_id()
    await store.put(user_id, document_id, DATA)
    await store.delete(user_id, document_id)
    with pytest.raises(ObjectNotFoundError):
        await store.get(user_id, document_id)
    await store.delete(user_id, document_id)  # best-effort cleanup may run twice


async def test_delete_user_removes_only_that_users_objects(
    store: DocumentStore, new_user: UserFactory
) -> None:
    user_a, user_b = new_user(), new_user()
    documents_a = [new_id() for _ in range(3)]
    document_b = new_id()
    for document_id in documents_a:
        await store.put(user_a, document_id, DATA)
    await store.put(user_b, document_b, DATA)

    assert await store.delete_user(user_a) == 3

    for document_id in documents_a:
        with pytest.raises(ObjectNotFoundError):
            await store.get(user_a, document_id)
    assert await store.get(user_b, document_b) == DATA


async def test_delete_user_pages_through_many_objects(
    store: DocumentStore, new_user: UserFactory
) -> None:
    if isinstance(store, S3DocumentStore):
        store.page_size = 2  # S3 lists and deletes at most 1000 keys per request
    user_id = new_user()
    for _ in range(5):
        await store.put(user_id, new_id(), DATA)
    assert await store.delete_user(user_id) == 5
    assert await store.delete_user(user_id) == 0


async def test_delete_user_without_objects_is_zero(
    store: DocumentStore, new_user: UserFactory
) -> None:
    assert await store.delete_user(new_user()) == 0


def test_object_key_holds_only_ids() -> None:
    user_id = UUID("01900000-0000-7000-8000-00000000000a")
    document_id = UUID("01900000-0000-7000-8000-0000000000d1")
    assert document_key(user_id, document_id) == (
        "users/01900000-0000-7000-8000-00000000000a/documents/01900000-0000-7000-8000-0000000000d1"
    )
    assert user_prefix(user_id) == "users/01900000-0000-7000-8000-00000000000a/"
    assert document_key(user_id, document_id).startswith(user_prefix(user_id))


def test_object_key_needs_uuid_objects() -> None:
    # A string id could carry "../" or another user's prefix into the key.
    with pytest.raises(TypeError):
        document_key("users/x", uuid.uuid4())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        document_key(uuid.uuid4(), "../other")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        user_prefix(str(uuid.uuid4()))  # type: ignore[arg-type]
