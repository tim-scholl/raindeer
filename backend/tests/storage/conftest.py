"""Document stores for the storage tests: the in-memory fake, and S3 against the dev SeaweedFS.

The S3 store (marker `seaweedfs`) is skipped when RAINDEER_S3_* isn't set or the gateway isn't
reachable (just up). It writes to the dev `documents` bucket under fresh user ids, and the
`new_user` fixture deletes every user it handed out afterwards.
"""

from collections.abc import AsyncIterator, Callable
from uuid import UUID

import pytest
from storage_support import live_s3_store

from raindeer.domain.ids import new_id
from raindeer.storage import DocumentStore
from raindeer.storage.memory import InMemoryDocumentStore


@pytest.fixture(params=["memory", pytest.param("s3", marks=pytest.mark.seaweedfs)])
async def store(request: pytest.FixtureRequest) -> AsyncIterator[DocumentStore]:
    """Each contract test runs against both stores."""
    if request.param == "memory":
        yield InMemoryDocumentStore()
        return
    s3 = await live_s3_store()
    yield s3
    s3.close()


@pytest.fixture
async def new_user(store: DocumentStore) -> AsyncIterator[Callable[[], UUID]]:
    """Hands out fresh user ids and deletes their objects after the test."""
    users: list[UUID] = []

    def make() -> UUID:
        users.append(new_id())
        return users[-1]

    yield make
    for user_id in users:
        await store.delete_user(user_id)
