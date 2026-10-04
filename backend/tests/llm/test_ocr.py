"""`LlmClient.ocr` (task 2.6): a page image or PDF through LiteLLM's `/v1/ocr` route."""

import base64
import json
from typing import Any

import httpx2
import pytest
from llm_support import (
    CTX,
    FIXTURES,
    ScriptedGateway,
    SleepRecorder,
    error_response,
    fixture_response,
    make_client,
)

from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelRequestError, ModelUnavailableError
from raindeer.llm.types import ImagePart, OcrPage, PdfDocument

PAGE_BYTES = b"TEST page bytes SENTINEL-page-0e5b"
ANSWER_SENTINEL = "SENTINEL-ocr-answer-93fd"


def _answer() -> dict[str, Any]:
    answer: dict[str, Any] = json.loads((FIXTURES / "ocr_response.json").read_text())
    return answer


def _decoded(url: str, media_type: str) -> bytes:
    prefix = f"data:{media_type};base64,"
    assert url.startswith(prefix)
    return base64.b64decode(url.removeprefix(prefix))


async def test_an_image_is_sent_as_an_image_url_document() -> None:
    gateway = ScriptedGateway([fixture_response("ocr_response.json")])
    async with make_client(gateway) as client:
        await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    (request,) = gateway.requests
    assert (request.method, request.path) == ("POST", "/v1/ocr")
    document = request.body["document"]
    assert request.body["model"] == Alias.OCR.value
    assert request.body["include_image_base64"] is False
    assert document["type"] == "image_url"
    assert _decoded(document["image_url"], "image/png") == PAGE_BYTES
    assert set(request.body) == {"model", "document", "include_image_base64"}


async def test_a_pdf_is_sent_as_a_document_url() -> None:
    gateway = ScriptedGateway([fixture_response("ocr_response.json")])
    async with make_client(gateway) as client:
        await client.ocr(Alias.OCR, PdfDocument(PAGE_BYTES), CTX)

    document = gateway.requests[0].body["document"]
    assert document["type"] == "document_url"
    assert _decoded(document["document_url"], "application/pdf") == PAGE_BYTES


async def test_pages_come_back_in_page_order() -> None:
    answer = _answer()
    answer["pages"].reverse()
    gateway = ScriptedGateway([httpx2.Response(200, json=answer)])
    async with make_client(gateway) as client:
        result = await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    assert result.pages == (
        OcrPage(index=0, markdown="TESTIASIAKIRJA - TEST DOCUMENT\n\nPäätös asumistuesta (TEST)"),
        OcrPage(index=1, markdown="Muutoksenhaku (TEST)"),
    )
    assert result.pages_processed == 2
    assert result.alias is Alias.OCR
    assert result.model == "test-ocr-model"
    assert result.usage is None
    assert result.attempts == 1


async def test_a_missing_usage_info_gives_no_page_count() -> None:
    answer = _answer()
    del answer["usage_info"]
    gateway = ScriptedGateway([httpx2.Response(200, json=answer)])
    async with make_client(gateway) as client:
        result = await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    assert result.pages_processed is None
    assert len(result.pages) == 2


def _duplicate_index() -> httpx2.Response:
    answer = _answer()
    answer["pages"][1]["index"] = 0
    answer["pages"][1]["markdown"] = ANSWER_SENTINEL
    return httpx2.Response(200, json=answer)


@pytest.mark.parametrize(
    "make_reply",
    [
        lambda: httpx2.Response(200, text=f"<html>{ANSWER_SENTINEL}</html>"),
        lambda: httpx2.Response(200, text=f'{{"pages": [{ANSWER_SENTINEL}'),
        lambda: httpx2.Response(200, json={"model": "x", "text": ANSWER_SENTINEL}),
        lambda: httpx2.Response(200, json={"pages": [{"index": 0, "text": ANSWER_SENTINEL}]}),
        lambda: httpx2.Response(200, json={"model": ANSWER_SENTINEL, "pages": []}),
        _duplicate_index,
    ],
    ids=[
        "html",
        "invalid-json",
        "no-pages",
        "page-without-markdown",
        "empty-pages",
        "duplicate-index",
    ],
)
async def test_a_malformed_answer_is_a_request_error_without_its_text(make_reply: Any) -> None:
    gateway = ScriptedGateway([make_reply()])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    assert caught.value.attempts == 1
    for shown in (str(caught.value), repr(caught.value)):
        assert ANSWER_SENTINEL not in shown
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


async def test_an_unavailable_gateway_is_retried_then_raised() -> None:
    gateway = ScriptedGateway(
        [httpx2.ConnectError("refused"), httpx2.ReadTimeout("slow"), error_response(503)]
    )
    sleep = SleepRecorder()
    async with make_client(gateway, max_retries=2, sleep=sleep) as client:
        with pytest.raises(ModelUnavailableError) as caught:
            await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    assert len(gateway.requests) == 3
    assert sleep.delays == [0.5, 1.0]
    assert caught.value.attempts == 3
    assert caught.value.reason == "status 503"


async def test_a_retry_that_succeeds_counts_its_attempts() -> None:
    gateway = ScriptedGateway([error_response(503), fixture_response("ocr_response.json")])
    async with make_client(gateway) as client:
        result = await client.ocr(Alias.OCR, PdfDocument(PAGE_BYTES), CTX)

    assert result.attempts == 2
    assert len(result.pages) == 2


async def test_a_rejected_request_fails_at_once() -> None:
    gateway = ScriptedGateway([error_response(400, message=f"bad document {ANSWER_SENTINEL}")])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.ocr(Alias.OCR, ImagePart("image/png", PAGE_BYTES), CTX)

    assert len(gateway.requests) == 1
    assert caught.value.status_code == 400
    assert ANSWER_SENTINEL not in str(caught.value)


def test_reprs_leave_out_the_document_and_page_text() -> None:
    page = OcrPage(index=0, markdown=ANSWER_SENTINEL)
    pdf = PdfDocument(PAGE_BYTES)

    assert ANSWER_SENTINEL not in repr(page)
    assert "SENTINEL-page-0e5b" not in repr(pdf)
