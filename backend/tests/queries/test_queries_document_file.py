"""GET /v1/documents/{id}/file: the user's own original file, decrypted (ADR-0015)."""

from collections.abc import Callable
from uuid import UUID

import httpx
import pytest
from query_support import Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.storage import StorageUnavailableError
from raindeer.storage.memory import InMemoryDocumentStore

# Not a real image: an upload checks only an image's leading bytes, and the route returns the
# stored bytes unchanged.
DATA = b"TEST document file sentinel 5k9w"


def _store(services: CommandServices) -> InMemoryDocumentStore:
    assert isinstance(services.document_store, InMemoryDocumentStore)
    return services.document_store


async def _uploaded(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    data: bytes = DATA,
) -> tuple[UUID, UUID]:
    """A user who uploaded `data` behind a PNG signature: (user, document)."""
    user_id = await register(services)
    sign_in(user_id)
    png = b"\x89PNG\r\n\x1a\n" + data
    response = await client.post("/v1/uploads", files={"file": ("TEST.png", png, "image/png")})
    assert response.status_code == 200
    (ref,) = response.json()["objects"]
    return user_id, UUID(ref["id"])


async def test_returns_the_original_bytes(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    _, document_id = await _uploaded(services, sign_in, client)

    response = await client.get(f"/v1/documents/{document_id}/file")

    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n\x1a\n" + DATA
    assert response.headers["content-type"] == "image/png"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="document-{document_id}.png"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_inline_shows_the_original_in_the_browser(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    # The document's page shows the original in a frame or as an image (task 10.16).
    _, document_id = await _uploaded(services, sign_in, client)

    response = await client.get(
        f"/v1/documents/{document_id}/file", params={"disposition": "inline"}
    )

    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n\x1a\n" + DATA
    assert response.headers["content-type"] == "image/png"
    assert response.headers["content-disposition"] == (
        f'inline; filename="document-{document_id}.png"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_another_disposition_is_refused(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    _, document_id = await _uploaded(services, sign_in, client)

    response = await client.get(
        f"/v1/documents/{document_id}/file", params={"disposition": "attachment"}
    )

    assert response.status_code == 422


@pytest.mark.parametrize("params", [{}, {"disposition": "inline"}])
async def test_another_users_file_is_not_found(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    params: dict[str, str],
) -> None:
    _, document_id = await _uploaded(services, sign_in, client)
    other = await register(services)
    sign_in(other)

    response = await client.get(f"/v1/documents/{document_id}/file", params=params)

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_an_unknown_document_is_not_found(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    response = await client.get("/v1/documents/01a13253-d7d8-7988-b1bd-9bd96d57c7b0/file")

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_a_document_without_its_object_is_not_found(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    document = await Seeder(services, user_id).document()

    response = await client.get(f"/v1/documents/{document.id}/file")

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_an_unavailable_store_is_503(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, document_id = await _uploaded(services, sign_in, client)

    async def unavailable(*args: object) -> bytes:
        raise StorageUnavailableError("TEST")

    monkeypatch.setattr(_store(services), "get", unavailable)

    response = await client.get(f"/v1/documents/{document_id}/file")

    assert (response.status_code, response.json()) == (503, {"detail": "storage_unavailable"})
