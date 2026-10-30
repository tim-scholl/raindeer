"""The path a document takes to its text and its extraction (task 3.9): the text layer, OCR text,
or the page images, chosen by `RAINDEER_INTAKE_IMAGE_PATH` and `RAINDEER_INTAKE_OCR`."""

import base64
import json
from collections.abc import Sequence
from datetime import date
from io import BytesIO
from typing import Any

import httpx2
import pytest
from PIL import Image
from pydantic import SecretStr
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from raindeer.config import IntakeOcr, Settings
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.intake.parsing import PageImage, ParsedDocument, page_images, parse
from raindeer.intake.paths import DocumentText, extract_document, read_text
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient

RECEIVED = date(2026, 9, 1)
# Over the image-page threshold of 50 characters.
TEXT_PAGE = "TEST Vuokrasopimus. Vuokra 650,00 euroa kuukaudessa alkaen 1.10.2026, Tampere."
ANSWER: dict[str, Any] = {
    "signed_date": None,
    "start_date": "2026-10-01",
    "end_date": None,
    "rent_monthly": {"cents": 65000, "currency": "EUR"},
    "utilities_monthly": None,
    "deposit": None,
    "municipality": "Tampere",
}


def _pdf(pages: Sequence[str | None]) -> bytes:
    """One page per item: a line of text, or None for a page with nothing on it (an image page)."""
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    for text in pages:
        if text is not None:
            canvas.drawString(72, A4[1] - 72, text)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _png() -> bytes:
    buffer = BytesIO()
    Image.new("L", (40, 20), 255).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeOcr:
    """An `OcrProvider` that answers with the page index; keeps the pages it was given."""

    def __init__(self, name: IntakeOcr) -> None:
        self.name: IntakeOcr = name
        self.calls: list[list[PageImage]] = []

    async def transcribe(
        self, pages: Sequence[PageImage], *, correlation_id: str | None = None
    ) -> list[str]:
        self.calls.append(list(pages))
        return [f"TEST ocr text of page {page.index}, 650,00 €" for page in pages]


class Gateway:
    """Answers every chat request with `ANSWER`; keeps the request bodies."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def client(self) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=RECORDED_EXTERNAL_ALIASES,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        message = {"role": "assistant", "content": json.dumps(ANSWER)}
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1_790_000_000,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            },
        )


def _sent_images(request: dict[str, Any]) -> list[bytes]:
    prefix = "data:image/png;base64,"
    parts = request["messages"][-1]["content"]
    return [
        base64.b64decode(part["image_url"]["url"].removeprefix(prefix))
        for part in parts
        if part["type"] == "image_url"
    ]


async def _extract(
    data: bytes, document: ParsedDocument, text: DocumentText, image_path: str
) -> tuple[Any, Gateway]:
    gateway = Gateway()
    async with gateway.client() as client:
        result = await extract_document(
            client,
            DocumentType.RENTAL_AGREEMENT,
            data,
            document,
            text,
            image_path,  # type: ignore[arg-type]
            received_on=RECEIVED,
        )
    return result, gateway


# --- Reading the text ---


async def test_a_document_with_a_text_layer_on_every_page_needs_no_ocr() -> None:
    data = _pdf([TEXT_PAGE, TEXT_PAGE])
    ocr = FakeOcr("hosted")

    text = await read_text(data, parse(data, "application/pdf"), ocr)

    assert ocr.calls == []
    assert text.parse_path is ParsePath.TEXT_LAYER
    assert [page.strip() for page in text.pages] == [TEXT_PAGE, TEXT_PAGE]


@pytest.mark.parametrize(
    ("provider", "parse_path"),
    [("hosted", ParsePath.OCR_HOSTED), ("vision", ParsePath.OCR_VISION)],
)
async def test_only_the_image_pages_go_to_ocr_and_keep_their_place(
    provider: IntakeOcr, parse_path: ParsePath
) -> None:
    data = _pdf([TEXT_PAGE, None, TEXT_PAGE, None])
    document = parse(data, "application/pdf")
    ocr = FakeOcr(provider)

    text = await read_text(data, document, ocr)

    (pages,) = ocr.calls
    assert [page.index for page in pages] == [1, 3]
    assert [page.data for page in pages] == [
        page.data for page in page_images(data, "application/pdf", [1, 3])
    ]
    assert text.parse_path is parse_path
    assert text.pages[0].strip() == TEXT_PAGE
    assert text.pages[1] == "TEST ocr text of page 1, 650,00 €"
    assert text.pages[2].strip() == TEXT_PAGE
    assert text.pages[3] == "TEST ocr text of page 3, 650,00 €"


async def test_an_uploaded_image_is_read_by_ocr() -> None:
    data = _png()
    ocr = FakeOcr("hosted")

    text = await read_text(data, parse(data, "image/png"), ocr)

    assert [page.index for page in ocr.calls[0]] == [0]
    assert text.pages == ("TEST ocr text of page 0, 650,00 €",)
    assert text.parse_path is ParsePath.OCR_HOSTED


def test_the_page_text_is_left_out_of_the_repr() -> None:
    text = DocumentText(("TEST secret page",), ParsePath.TEXT_LAYER)

    assert "secret" not in repr(text)


# --- Extracting ---


@pytest.mark.parametrize("image_path", ["ocr", "vision"])
async def test_a_text_layer_document_is_extracted_from_its_text(image_path: str) -> None:
    data = _pdf([TEXT_PAGE])
    document = parse(data, "application/pdf")
    text = await read_text(data, document, FakeOcr("hosted"))

    result, gateway = await _extract(data, document, text, image_path)

    assert result.parse_path is ParsePath.TEXT_LAYER
    assert result.alias is Alias.EXTRACT
    (request,) = gateway.requests
    assert TEXT_PAGE in request["messages"][-1]["content"]


async def test_the_ocr_path_extracts_from_the_ocr_text() -> None:
    data = _pdf([None])
    document = parse(data, "application/pdf")
    text = await read_text(data, document, FakeOcr("vision"))

    result, gateway = await _extract(data, document, text, "ocr")

    assert result.parse_path is ParsePath.OCR_VISION
    assert result.alias is Alias.EXTRACT
    (request,) = gateway.requests
    assert "TEST ocr text of page 0" in request["messages"][-1]["content"]


async def test_the_vision_path_sends_every_page_image_and_grounds_on_the_ocr_text() -> None:
    # The rent is only on the image page, so it can only ground on that page's OCR text.
    without_rent = "TEST Vuokrasopimus alkaen 1.10.2026, Tampere. Vuokranantaja TEST Oy."
    data = _pdf([without_rent, None])
    document = parse(data, "application/pdf")
    ocr = FakeOcr("hosted")
    text = await read_text(data, document, ocr)

    result, gateway = await _extract(data, document, text, "vision")

    assert result.parse_path is ParsePath.VISION
    assert result.alias is Alias.VISION
    (request,) = gateway.requests
    assert _sent_images(request) == [
        page.data for page in page_images(data, "application/pdf", [0, 1])
    ]
    # The start date grounds on page 0's text layer, the rent on page 1's OCR text.
    flagged = {issue.field for issue in result.issues}
    assert "rent_monthly" not in flagged
    assert "start_date" not in flagged


# --- Settings ---


def test_the_ocr_path_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAINDEER_INTAKE_IMAGE_PATH", raising=False)
    settings = Settings(database_url="postgresql://test")  # type: ignore[arg-type]

    assert settings.intake_image_path == "ocr"


def test_an_unknown_image_path_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_INTAKE_IMAGE_PATH", "docling")
    with pytest.raises(ValueError, match="intake_image_path"):
        Settings(database_url="postgresql://test")  # type: ignore[arg-type]
