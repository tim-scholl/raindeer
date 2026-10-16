"""No prompt or response text reaches the logs, at DEBUG, on success, failure and retry
(ADR-0013, AGENTS rule 6)."""

import base64
import io
import logging
from collections.abc import Iterator

import httpx2
import pytest
from llm_support import (
    CTX,
    ScriptedGateway,
    chat_response,
    embedding_response,
    error_response,
    make_client,
)
from pydantic import BaseModel

from raindeer.llm.aliases import Alias
from raindeer.llm.errors import (
    EgressRefusedError,
    ModelRequestError,
    ModelUnavailableError,
    StructuredOutputError,
)
from raindeer.llm.types import ImagePart, Message, PdfDocument
from raindeer.log import configure_logging

PROMPT_SENTINEL = "SENTINEL-prompt-91b2"
ANSWER_SENTINEL = "SENTINEL-answer-5d0c"
MESSAGES = [Message("system", f"TEST {PROMPT_SENTINEL}"), Message("user", PROMPT_SENTINEL)]


class Answer(BaseModel):
    text: str


@pytest.fixture
def json_log() -> Iterator[io.StringIO]:
    """The app's logging at DEBUG, with its JSON handler writing to a buffer instead of stdout."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    configure_logging("DEBUG")
    buffer = io.StringIO()
    (handler,) = root.handlers
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(buffer)
    try:
        yield buffer
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)


async def test_no_sentinel_in_logs(json_log: io.StringIO) -> None:
    gateway = ScriptedGateway(
        [
            # chat: unavailable, then an answer
            error_response(503, message=f"overloaded {PROMPT_SENTINEL}"),
            httpx2.ConnectError(f"refused {PROMPT_SENTINEL}"),
            chat_response(ANSWER_SENTINEL),
            # structured: invalid, then valid
            chat_response(f"{{'text': {ANSWER_SENTINEL}"),
            chat_response(f'{{"text": "{ANSWER_SENTINEL}"}}'),
            # structured: invalid twice
            chat_response(ANSWER_SENTINEL),
            chat_response(ANSWER_SENTINEL),
            # chat: rejected, with the prompt echoed in the error body
            error_response(400, message=f"bad request: {PROMPT_SENTINEL}"),
            # chat: unavailable until the retries run out
            httpx2.ReadTimeout(PROMPT_SENTINEL),
            error_response(500, message=PROMPT_SENTINEL),
            error_response(429, message=PROMPT_SENTINEL),
            # embed
            embedding_response({0: [0.1, 0.2]}),
            # rerank, malformed, quoting the documents
            httpx2.Response(200, json={"results": [{"index": ANSWER_SENTINEL}]}),
        ]
    )
    async with make_client(gateway) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
        await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)
        with pytest.raises(StructuredOutputError) as invalid:
            await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)
        with pytest.raises(ModelRequestError) as rejected:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
        with pytest.raises(ModelUnavailableError) as unavailable:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
        await client.embed(Alias.EMBED, [PROMPT_SENTINEL], CTX)
        with pytest.raises(ModelRequestError) as malformed:
            await client.rerank(Alias.RERANK, PROMPT_SENTINEL, [PROMPT_SENTINEL], CTX)
    errors = [caught.value for caught in (invalid, rejected, unavailable, malformed)]

    assert gateway.replies == []
    assert all(PROMPT_SENTINEL in str(r.body) for r in gateway.requests if r.body)

    logged = json_log.getvalue()
    # The client, the SDK and httpx2 all logged, so the checks below mean something.
    for logger_name in ("raindeer.llm.client", "openai._base_client", "httpx2"):
        assert f'"logger": "{logger_name}"' in logged
    assert '"event": "llm.retry"' in logged
    captured = logged + "".join(repr(e) + str(e) for e in errors)
    assert PROMPT_SENTINEL not in captured
    assert ANSWER_SENTINEL not in captured


async def test_no_image_document_or_ocr_text_in_logs(json_log: io.StringIO) -> None:
    image_bytes = f"TEST image {PROMPT_SENTINEL}".encode()
    pdf_bytes = f"TEST pdf {PROMPT_SENTINEL}".encode()
    ocr_answer = {"model": "test-ocr-model", "pages": [{"index": 0, "markdown": ANSWER_SENTINEL}]}
    gateway = ScriptedGateway(
        [
            # image chat: unavailable, then an answer
            error_response(503, message=f"overloaded {PROMPT_SENTINEL}"),
            chat_response(ANSWER_SENTINEL),
            # ocr: a timeout, then an answer
            httpx2.ReadTimeout(PROMPT_SENTINEL),
            httpx2.Response(200, json=ocr_answer),
            # ocr: rejected, with the document echoed in the error body
            error_response(400, message=f"bad document: {PROMPT_SENTINEL}"),
            # ocr: malformed, quoting the page text
            httpx2.Response(200, json={"pages": [{"index": 0, "text": ANSWER_SENTINEL}]}),
        ]
    )
    image_message = Message("user", PROMPT_SENTINEL, images=(ImagePart("image/png", image_bytes),))
    async with make_client(gateway) as client:
        await client.chat(Alias.VISION, [image_message], CTX)
        await client.ocr(Alias.OCR, ImagePart("image/jpeg", image_bytes), CTX)
        with pytest.raises(ModelRequestError) as rejected:
            await client.ocr(Alias.OCR, PdfDocument(pdf_bytes), CTX)
        with pytest.raises(ModelRequestError) as malformed:
            await client.ocr(Alias.OCR, PdfDocument(pdf_bytes), CTX)
    errors = [caught.value for caught in (rejected, malformed)]

    assert gateway.replies == []
    logged = json_log.getvalue()
    for logger_name in ("raindeer.llm.client", "openai._base_client", "httpx2"):
        assert f'"logger": "{logger_name}"' in logged
    assert '"event": "llm.retry"' in logged
    captured = logged + "".join(repr(e) + str(e) for e in errors)
    assert PROMPT_SENTINEL not in captured
    assert ANSWER_SENTINEL not in captured
    for data in (image_bytes, pdf_bytes):
        assert base64.b64encode(data).decode() not in captured
    assert "base64," not in captured


def test_chatty_loggers_stay_above_debug(json_log: io.StringIO) -> None:
    # httpcore2 logs response headers and Langfuse full spans at DEBUG (task 2.5).
    assert logging.getLogger("httpcore2").getEffectiveLevel() == logging.INFO
    assert logging.getLogger("langfuse").getEffectiveLevel() == logging.WARNING


async def test_no_content_in_the_egress_refusal_log(json_log: io.StringIO) -> None:
    # ADR-0017: a refused call logs the alias and a reason code, never what it would have sent.
    external = frozenset({Alias.EXTRACT, Alias.VISION})
    image_message = Message("user", PROMPT_SENTINEL, images=(ImagePart("image/png", b"TEST"),))
    async with make_client(ScriptedGateway([]), external_aliases=external) as client:
        with pytest.raises(EgressRefusedError) as text_refused:
            await client.chat(Alias.EXTRACT, MESSAGES, CTX)
        with pytest.raises(EgressRefusedError) as image_refused:
            await client.ocr(Alias.VISION, PdfDocument(PROMPT_SENTINEL.encode()), CTX)
        with pytest.raises(EgressRefusedError):
            await client.chat(Alias.VISION, [image_message], CTX)
    logged = json_log.getvalue()
    assert logged.count('"event": "llm.egress_refused"') == 3
    assert '"reason": "unredacted_text"' in logged
    assert '"reason": "document"' in logged
    captured = logged + "".join(repr(e.value) + str(e.value) for e in (text_refused, image_refused))
    assert PROMPT_SENTINEL not in captured
