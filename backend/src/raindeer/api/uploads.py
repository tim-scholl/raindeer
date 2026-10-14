"""POST /v1/uploads: a user's document file, checked, encrypted, stored and registered (ADR-0015).

Order of writes: the encrypted object is stored under a new document id, then
`register_document` runs with that id. If the command fails, or returns a document this user
had already uploaded, the object just stored is deleted again (best effort).

The body is read here, not through Starlette's form parser: that parser writes files over 1 MB
to a temporary file on disk, in plaintext. Here the file stays in memory, and the read stops as
soon as the body is larger than any accepted upload.
"""

from typing import Annotated, Any, Final
from uuid import UUID

import pypdfium2
import pypdfium2.raw as pdfium
import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

from raindeer.api.commands import error_status
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import (
    Actor,
    CommandError,
    CommandResult,
    CommandServices,
    dispatch,
)
from raindeer.commands.register_document import MAX_PAGES, DocumentMime
from raindeer.domain.ids import new_id
from raindeer.intake.parsing import PDFIUM_LOCK
from raindeer.queries._view import ViewNotFoundError, load_data_key
from raindeer.security.crypto import FileCipher, file_hash
from raindeer.security.keys import DataKey
from raindeer.storage import DocumentStore, StorageError

logger = structlog.get_logger(__name__)

MAX_FILE_BYTES: Final = 20 * 1024 * 1024
# Room for the boundary and the part headers around the file.
_MULTIPART_OVERHEAD: Final = 64 * 1024
FILE_FIELD: Final = "file"

_SIGNATURES: Final[tuple[tuple[bytes, DocumentMime], ...]] = (
    (b"%PDF-", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)


class UploadResult(CommandResult):
    """`register_document`'s result; `duplicate` when the user had already uploaded the file."""

    duplicate: bool


class _Refused(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code


_REQUEST_BODY: Final[dict[str, Any]] = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": [FILE_FIELD],
                "properties": {FILE_FIELD: {"type": "string", "format": "binary"}},
            }
        }
    },
}

_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
    status.HTTP_404_NOT_FOUND: {"description": "No such user (deleted)"},
    status.HTTP_413_CONTENT_TOO_LARGE: {"description": "file_too_large"},
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"description": "unsupported_type"},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "description": "invalid_form, one_file_required, too_many_pages, encrypted_pdf or "
        "unreadable_pdf"
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "storage_unavailable"},
}

router = APIRouter(prefix="/v1", tags=["uploads"])


@router.post(
    "/uploads",
    operation_id="upload_document",
    openapi_extra={"requestBody": _REQUEST_BODY},
    responses=_RESPONSES,
)
async def upload_document(
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
    services: Annotated[CommandServices, Depends(get_command_services)],
) -> UploadResult:
    try:
        body = await _read_body(request)
        data = await run_in_threadpool(_file_part, request.headers.get("content-type"), body)
        del body
        mime = _detect_type(data)
        pages = await run_in_threadpool(_pdf_pages, data) if mime == "application/pdf" else 1
    except _Refused as refusal:
        # The reason code only: nothing about the file is logged.
        logger.info("upload_refused", reason=refusal.code)
        raise HTTPException(refusal.status_code, detail=refusal.code) from None
    return await _store_and_register(services, principal, data, mime, pages)


async def _read_body(request: Request) -> bytearray:
    limit = MAX_FILE_BYTES + _MULTIPART_OVERHEAD
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _Refused(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise _Refused(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    # Not copied to bytes: an upload already holds the body, the file part and the ciphertext.
    return body


class _FormReader:
    """Collects the parts named `file` from python-multipart's callbacks, in memory."""

    def __init__(self) -> None:
        self.files: list[bytes] = []
        self.complete = False
        self._headers: dict[bytes, bytes] = {}
        self._field = b""
        self._value = b""
        self._data = bytearray()

    def callbacks(self) -> Any:
        return {
            "on_part_begin": self._part_begin,
            "on_header_field": self._header_field,
            "on_header_value": self._header_value,
            "on_header_end": self._header_end,
            "on_part_data": self._part_data,
            "on_part_end": self._part_end,
            "on_end": self._end,
        }

    def _part_begin(self) -> None:
        self._headers = {}
        self._data = bytearray()

    def _header_field(self, data: bytes, start: int, end: int) -> None:
        self._field += data[start:end]

    def _header_value(self, data: bytes, start: int, end: int) -> None:
        self._value += data[start:end]

    def _header_end(self) -> None:
        self._headers[self._field.lower()] = self._value
        self._field = self._value = b""

    def _part_data(self, data: bytes, start: int, end: int) -> None:
        self._data += data[start:end]

    def _part_end(self) -> None:
        # The file name and declared type are ignored: the type comes from the leading bytes,
        # and the name often holds a person's name or identity code.
        _, options = parse_options_header(self._headers.get(b"content-disposition"))
        if options.get(b"name") == FILE_FIELD.encode():
            self.files.append(bytes(self._data))
        self._data = bytearray()

    def _end(self) -> None:
        self.complete = True


def _file_part(content_type: str | None, body: bytearray) -> bytes:
    """The one `file` part of a multipart/form-data body."""
    kind, options = parse_options_header(content_type)
    boundary = options.get(b"boundary")
    if kind != b"multipart/form-data" or not boundary:
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_form")
    reader = _FormReader()
    try:
        parser = MultipartParser(boundary, reader.callbacks())
        # Annotated as bytes; the parser only indexes, slices and searches, which a bytearray
        # supports the same way (the route's tests run on one).
        parser.write(body)  # type: ignore[arg-type]
        parser.finalize()
    except (MultipartParseError, ValueError):
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_form") from None
    if not reader.complete:
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_form")
    if len(reader.files) != 1:
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "one_file_required")
    (data,) = reader.files
    if len(data) > MAX_FILE_BYTES:
        raise _Refused(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    return data


def _detect_type(data: bytes) -> DocumentMime:
    for signature, mime in _SIGNATURES:
        if data.startswith(signature):
            return mime
    # HEIC from phones among them, until the frontend converts it (phase 8).
    raise _Refused(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported_type")


def _pdf_pages(data: bytes) -> int:
    """The page count; refuses encrypted PDFs (open or permissions password) and broken ones."""
    # PDFium is not thread-safe; uploads inspect PDFs in the thread pool one at a time.
    with PDFIUM_LOCK:
        try:
            pdf = pypdfium2.PdfDocument(data)
        except pypdfium2.PdfiumError as error:
            if error.err_code == pdfium.FPDF_ERR_PASSWORD:
                raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "encrypted_pdf") from None
            raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable_pdf") from None
        try:
            # -1: no security handler. An owner password alone still encrypts the content.
            if pdfium.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
                raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "encrypted_pdf")
            pages = len(pdf)
        finally:
            pdf.close()
    if pages < 1:
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable_pdf")
    if pages > MAX_PAGES:
        raise _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, "too_many_pages")
    return pages


async def _store_and_register(
    services: CommandServices,
    principal: Principal,
    data: bytes,
    mime: DocumentMime,
    pages: int,
) -> UploadResult:
    user_id = principal.user_id
    try:
        async with services.session_factory() as session:
            key = await load_data_key(session, services.key_provider, user_id)
    except ViewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None
    document_id = new_id()
    # Off the event loop: HMAC and AES-GCM over up to 20 MB.
    sha256, ciphertext = await run_in_threadpool(_hash_and_encrypt, key, user_id, document_id, data)
    store = services.document_store
    try:
        await store.put(user_id, document_id, ciphertext)
    except StorageError as error:
        logger.warning("upload_store_failed", error=type(error).__name__)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="storage_unavailable"
        ) from None
    try:
        result = await dispatch(
            services,
            "register_document",
            {"document_id": document_id, "sha256": sha256, "mime": mime, "pages": pages},
            actor=Actor.user(user_id),
            user_id=user_id,
            # A retried upload is recognised by the file hash, so every request gets its own key.
            idempotency_key=new_id(),
        )
    except CommandError as error:
        await _discard(store, principal, document_id)
        raise HTTPException(error_status(error), detail=error.code) from None
    except Exception:
        await _discard(store, principal, document_id)
        raise
    (ref,) = result.objects
    duplicate = ref.id != document_id
    if duplicate:
        await _discard(store, principal, document_id)
    return UploadResult(
        event_id=result.event_id,
        replayed=result.replayed,
        objects=result.objects,
        duplicate=duplicate,
    )


def _hash_and_encrypt(
    key: DataKey, user_id: UUID, document_id: UUID, data: bytes
) -> tuple[str, bytes]:
    return file_hash(key, data), FileCipher(key, user_id).encrypt(document_id, data)


async def _discard(store: DocumentStore, principal: Principal, document_id: UUID) -> None:
    """Deletes an object no document row points at; a leftover is unreadable without its row."""
    try:
        await store.delete(principal.user_id, document_id)
    except StorageError as error:
        logger.warning(
            "upload_object_not_discarded",
            document_id=str(document_id),
            error=type(error).__name__,
        )
