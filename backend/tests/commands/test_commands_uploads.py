"""POST /v1/uploads: limits by leading bytes, encrypted storage, one document per file (ADR-0015).

Files are built here (reportlab, Pillow) and carry only TEST text. The store is the in-memory
fake from the `services` fixture, so every test can see exactly what was stored.
"""

import base64
import io
from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from command_support import read_events, register, user_key
from fastapi import FastAPI
from PIL import Image
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

from raindeer.api.app import create_app
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.api.uploads import MAX_FILE_BYTES
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.config import Settings
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Document
from raindeer.security.crypto import FieldCipher, FileCipher, file_hash
from raindeer.storage import StorageUnavailableError, document_key
from raindeer.storage.memory import InMemoryDocumentStore

TEXT = "TEST upload sentinel 7q2x"


def _pdf(pages: int = 1, encrypt: StandardEncryption | None = None) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, encrypt=encrypt)
    pdf.setPageCompression(0)
    for page in range(pages):
        pdf.drawString(72, 720, f"{TEXT} page {page + 1}")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


# An HEIC file starts with an ISO-BMFF `ftyp` box naming the brand.
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + bytes(64)


@pytest.fixture
def app(services: CommandServices, migrated_database: str) -> FastAPI:
    settings = Settings(
        database_url=migrated_database,
        master_key=base64.b64encode(bytes(32)).decode(),
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    app = create_app(settings)
    app.dependency_overrides[get_command_services] = lambda: services
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _store(services: CommandServices) -> InMemoryDocumentStore:
    assert isinstance(services.document_store, InMemoryDocumentStore)
    return services.document_store


async def _signed_in(services: CommandServices, app: FastAPI) -> UUID:
    user_id = await register(services)
    app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)
    return user_id


async def _upload(
    client: httpx.AsyncClient,
    data: bytes,
    name: str = "TEST.pdf",
    content_type: str = "application/pdf",
) -> httpx.Response:
    return await client.post("/v1/uploads", files={"file": (name, data, content_type)})


async def _documents(services: CommandServices, user_id: UUID) -> list[Document]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DocumentRepository(session, cipher).list()


async def test_a_pdf_is_stored_encrypted_and_registered(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    data = _pdf(pages=3)

    response = await _upload(client, data, name="TEST Virtanen 010101-900R.pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["duplicate"] is False and body["replayed"] is False
    (ref,) = body["objects"]
    assert (ref["type"], ref["status"]) == ("document", "received")
    document_id = UUID(ref["id"])
    (document,) = await _documents(services, user_id)
    assert (document.id, document.mime, document.pages) == (document_id, "application/pdf", 3)
    # The stored object is ciphertext under a key of ids only; the file name is kept nowhere.
    store = _store(services)
    assert list(store.objects) == [document_key(user_id, document_id)]
    stored = store.objects[document_key(user_id, document_id)]
    assert TEXT.encode() not in stored and data not in stored
    async with services.session_factory() as session:
        key = await user_key(session, user_id)
    assert FileCipher(key, user_id).decrypt(document_id, stored) == data
    assert document.sha256 == file_hash(key, data)
    assert "Virtanen" not in document.model_dump_json()


@pytest.mark.parametrize(
    ("data", "mime"),
    [(_png(), "image/png"), (_jpeg(), "image/jpeg")],
)
async def test_images_are_one_page(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient, data: bytes, mime: str
) -> None:
    user_id = await _signed_in(services, app)

    response = await _upload(client, data, name="TEST.img", content_type="text/plain")

    assert response.status_code == 200
    (document,) = await _documents(services, user_id)
    assert (document.mime, document.pages) == (mime, 1)


async def test_a_pdf_named_png_is_stored_as_a_pdf(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    # The type comes from the leading bytes, never from the name or declared type (ADR-0015).
    user_id = await _signed_in(services, app)

    response = await _upload(client, _pdf(), name="TEST.png", content_type="image/png")

    assert response.status_code == 200
    (document,) = await _documents(services, user_id)
    assert document.mime == "application/pdf"


@pytest.mark.parametrize(
    ("data", "name", "status", "code"),
    [
        (b"TEST plain text, not a PDF\n", "TEST.pdf", 415, "unsupported_type"),
        (HEIC, "TEST.heic", 415, "unsupported_type"),
        (b"", "TEST.pdf", 415, "unsupported_type"),
        (b"%PDF-" + bytes(21 * 1024 * 1024), "TEST.pdf", 413, "file_too_large"),
        (b"%PDF-" + bytes(MAX_FILE_BYTES - 4), "TEST.pdf", 413, "file_too_large"),
        (_pdf(pages=31), "TEST.pdf", 422, "too_many_pages"),
        (
            _pdf(encrypt=StandardEncryption("TEST-user", "TEST-owner")),
            "TEST.pdf",
            422,
            "encrypted_pdf",
        ),
        (_pdf(encrypt=StandardEncryption("", "TEST-owner")), "TEST.pdf", 422, "encrypted_pdf"),
        (b"%PDF-1.7\nTEST broken", "TEST.pdf", 422, "unreadable_pdf"),
    ],
    ids=[
        "text-named-pdf",
        "heic",
        "empty",
        "21-mb",
        "one-byte-over",
        "31-pages",
        "open-password",
        "owner-password",
        "broken-pdf",
    ],
)
async def test_refused_files_store_nothing(
    services: CommandServices,
    app: FastAPI,
    client: httpx.AsyncClient,
    data: bytes,
    name: str,
    status: int,
    code: str,
) -> None:
    user_id = await _signed_in(services, app)

    response = await _upload(client, data, name=name)

    assert (response.status_code, response.json()) == (status, {"detail": code})
    assert _store(services).objects == {}
    assert await _documents(services, user_id) == []
    assert [event.command for event in await read_events(services, user_id)] == ["register_user"]


async def test_thirty_pages_and_twenty_megabytes_are_accepted(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    thirty = _pdf(pages=30)
    # Padding after %%EOF: still a readable PDF, exactly at the size limit.
    at_limit = thirty + b"\n" * (MAX_FILE_BYTES - len(thirty))

    response = await _upload(client, at_limit)

    assert response.status_code == 200


async def test_a_file_under_another_name_is_refused(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)

    response = await client.post(
        "/v1/uploads",
        files={"other": ("TEST.pdf", _pdf(), "application/pdf")},
        data={"note": "TEST"},
    )

    assert (response.status_code, response.json()) == (422, {"detail": "one_file_required"})
    assert _store(services).objects == {}


async def test_two_file_parts_are_refused(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    files = [("file", ("TEST1.pdf", _pdf(), "application/pdf"))] * 2

    response = await client.post("/v1/uploads", files=files)

    assert (response.status_code, response.json()) == (422, {"detail": "one_file_required"})
    assert _store(services).objects == {}


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("application/pdf", b"%PDF-"),
        ("application/x-www-form-urlencoded", b"file=TEST"),
        ("multipart/form-data", b"--x\r\n"),
        ("multipart/form-data; boundary=x", b"--x\r\nContent-Disposition: form-data"),
    ],
    ids=["not-multipart", "urlencoded", "no-boundary", "truncated"],
)
async def test_a_broken_form_is_refused(
    services: CommandServices,
    app: FastAPI,
    client: httpx.AsyncClient,
    content_type: str,
    body: bytes,
) -> None:
    await _signed_in(services, app)

    response = await client.post(
        "/v1/uploads", content=body, headers={"Content-Type": content_type}
    )

    assert (response.status_code, response.json()) == (422, {"detail": "invalid_form"})


async def test_an_oversized_content_length_is_refused_before_reading(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    headers = {
        "Content-Type": "multipart/form-data; boundary=x",
        "Content-Length": str(30 * 1024 * 1024),
    }

    response = await client.post("/v1/uploads", content=b"--x--\r\n", headers=headers)

    assert (response.status_code, response.json()) == (413, {"detail": "file_too_large"})


async def test_the_same_file_twice_gives_one_document_and_one_object(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    data = _pdf()

    first = (await _upload(client, data)).json()
    again = (await _upload(client, data, name="TEST copy.pdf")).json()

    assert again["duplicate"] is True
    assert again["objects"] == first["objects"]
    (document,) = await _documents(services, user_id)
    assert list(_store(services).objects) == [document_key(user_id, document.id)]


async def test_another_users_identical_file_is_a_separate_document(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    data = _pdf()
    owner = await _signed_in(services, app)
    await _upload(client, data)
    other = await _signed_in(services, app)

    response = await _upload(client, data)

    assert response.json()["duplicate"] is False
    (mine,) = await _documents(services, owner)
    (theirs,) = await _documents(services, other)
    assert mine.id != theirs.id
    # The keyed hash differs per user (ADR-0015).
    assert mine.sha256 != theirs.sha256
    assert len(_store(services).objects) == 2


async def test_a_failing_command_leaves_no_object(
    services: CommandServices,
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = await _signed_in(services, app)
    stored: list[str] = []
    store = _store(services)
    original_put = store.put

    async def recording_put(user: UUID, document_id: UUID, data: bytes) -> None:
        await original_put(user, document_id, data)
        stored.append(document_key(user, document_id))

    async def failing_dispatch(*args: object, **kwargs: object) -> None:
        assert stored, "the object is stored before the command runs"
        raise RuntimeError("TEST command failure")

    monkeypatch.setattr(store, "put", recording_put)
    monkeypatch.setattr("raindeer.api.uploads.dispatch", failing_dispatch)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as failing:
        response = await _upload(failing, _pdf())

    assert response.status_code == 500
    assert len(stored) == 1
    assert store.objects == {}
    assert await _documents(services, user_id) == []


async def test_a_refused_command_leaves_no_object(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    # The user was deleted between loading the key and the command: 404, and the object goes.
    user_id = await _signed_in(services, app)
    store = _store(services)
    original_put = store.put

    async def put_then_delete_account(user: UUID, document_id: UUID, data: bytes) -> None:
        await original_put(user, document_id, data)
        await dispatch(
            services,
            "delete_account",
            {"confirm": True},
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )

    store.put = put_then_delete_account  # type: ignore[method-assign]

    response = await _upload(client, _pdf())

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})
    assert store.objects == {}


async def test_an_unavailable_store_registers_nothing(
    services: CommandServices,
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = await _signed_in(services, app)

    async def unavailable(*args: object) -> None:
        raise StorageUnavailableError("TEST")

    monkeypatch.setattr(_store(services), "put", unavailable)

    response = await _upload(client, _pdf())

    assert (response.status_code, response.json()) == (503, {"detail": "storage_unavailable"})
    assert await _documents(services, user_id) == []


async def test_a_deleted_user_gets_404(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    response = await _upload(client, _pdf())

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})
    assert _store(services).objects == {}


async def test_needs_a_signed_in_user(app: FastAPI, client: httpx.AsyncClient) -> None:
    response = await _upload(client, _pdf())
    assert response.status_code == 401


def test_register_document_has_no_command_route(app: FastAPI) -> None:
    paths = app.openapi()["paths"]
    assert "/v1/commands/register_document" not in paths
    body = paths["/v1/uploads"]["post"]["requestBody"]["content"]["multipart/form-data"]
    assert body["schema"]["properties"] == {"file": {"type": "string", "format": "binary"}}
    response = paths["/v1/uploads"]["post"]["responses"]["200"]["content"]["application/json"]
    assert response["schema"] == {"$ref": "#/components/schemas/UploadResult"}


async def test_logs_hold_no_file_name_or_content(
    services: CommandServices,
    migrated_database: str,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    name = "TEST Lognimi 010101-900R.pdf"
    # create_app configures logging here, so its handler writes to the captured stdout.
    app = create_app(
        Settings(
            database_url=migrated_database,
            master_key=base64.b64encode(bytes(32)).decode(),
            oidc_issuer="http://issuer.test/realms/raindeer",
        )
    )
    app.dependency_overrides[get_command_services] = lambda: services
    await _signed_in(services, app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        accepted = await _upload(client, _pdf(), name=name)
        refused = await _upload(client, _pdf(pages=31), name=name)
        duplicate = await _upload(client, _pdf(), name=name)

    assert [accepted.status_code, refused.status_code, duplicate.status_code] == [200, 422, 200]
    captured = capsys.readouterr()
    output = captured.out + captured.err + caplog.text
    assert '"upload_refused"' in output
    for value in (name, "Lognimi", "010101-900R", TEXT):
        assert value not in output
