"""Model call tracing (ADR-0014, task 2.5): one observation per call with alias, prompt and
outcome; text only with content tracing on; only the client's spans exported."""

import base64
import importlib.metadata
import io
import json
import logging
from collections.abc import Callable, Iterator

import httpx
import httpx2
import pytest
from llm_support import (
    CTX,
    FIXTURES,
    ScriptedGateway,
    Traced,
    attribute,
    chat_response,
    embedding_response,
    error_response,
    fixture_response,
    make_client,
    make_tracer,
    metadata,
    span_text,
)
from opentelemetry import trace as otel_trace
from opentelemetry.sdk.trace import ReadableSpan
from pydantic import BaseModel

from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelRequestError, ModelUnavailableError, StructuredOutputError
from raindeer.llm.types import ImagePart, Message, PdfDocument
from raindeer.log import configure_logging

PROMPT_SENTINEL = "SENTINEL-prompt-3e7a"
ANSWER_SENTINEL = "SENTINEL-answer-c41f"
MESSAGES = [Message("system", f"TEST {PROMPT_SENTINEL}"), Message("user", PROMPT_SENTINEL)]
IMAGE_BYTES = b"TEST image SENTINEL-image-58d1"
IMAGE = ImagePart("image/png", IMAGE_BYTES)
IMAGE_MESSAGES = [Message("user", PROMPT_SENTINEL, images=(IMAGE,))]


def _no_image_bytes(exported: str) -> None:
    assert "SENTINEL-image-58d1" not in exported
    assert base64.b64encode(IMAGE_BYTES).decode() not in exported
    assert "base64," not in exported
    # The Langfuse SDK swaps a data URI in input or output for this reference and uploads the
    # bytes as media, so a leak may show up only as the reference.
    assert "@@@langfuseMedia" not in exported


class Answer(BaseModel):
    text: str


@pytest.fixture
def make_traced(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Traced]]:
    # The Langfuse SDK talks to its API through `httpx` (media uploads, for one); a test tracer
    # must never need it. The request is refused with a 403, on which the SDK gives up at once,
    # and the test fails below. `pytest.fail` in the SDK's upload thread would kill the thread
    # without marking its job done, so `flush` and `shutdown` would wait forever (task 2.6).
    attempted: list[str] = []

    def refuse_httpx(transport: object, request: httpx.Request) -> httpx.Response:
        attempted.append(f"{request.method} {request.url}")
        return httpx.Response(403, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse_httpx)
    created: list[Traced] = []

    def make(*, content: bool = False) -> Traced:
        traced = make_tracer(content=content)
        created.append(traced)
        return traced

    yield make
    for traced in created:
        traced.tracer.shutdown()
    assert attempted == [], f"would reach Langfuse: {attempted}"


@pytest.fixture
def traced(make_traced: Callable[..., Traced]) -> Traced:
    return make_traced()


def _common(span: ReadableSpan, alias: Alias) -> None:
    assert metadata(span, "alias") == alias.value
    assert metadata(span, "prompt_name") == CTX.prompt_name
    assert metadata(span, "prompt_version") == CTX.prompt_version
    assert metadata(span, "correlation_id") == CTX.correlation_id
    assert attribute(span, "langfuse.version") == CTX.prompt_version


async def test_chat_creates_one_generation(traced: Traced) -> None:
    gateway = ScriptedGateway([error_response(503), chat_response("TEST answer")])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    (span,) = traced.spans()
    assert span.name == "llm.chat"
    assert attribute(span, "langfuse.observation.type") == "generation"
    _common(span, Alias.EXPLAIN)
    assert metadata(span, "outcome") == "ok"
    assert metadata(span, "attempts") == 2
    assert metadata(span, "retries") == 1
    assert attribute(span, "langfuse.observation.model.name") == "test-model"
    assert json.loads(str(attribute(span, "langfuse.observation.usage_details"))) == {
        "input": 11,
        "output": 7,
    }


async def test_embed_creates_one_embedding_observation(traced: Traced) -> None:
    gateway = ScriptedGateway([embedding_response({0: [0.1], 1: [0.2]})])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.embed(Alias.EMBED, ["TEST a", "TEST b"], CTX)

    (span,) = traced.spans()
    assert span.name == "llm.embed"
    assert attribute(span, "langfuse.observation.type") == "embedding"
    _common(span, Alias.EMBED)
    assert metadata(span, "outcome") == "ok"
    assert metadata(span, "attempts") == 1
    assert metadata(span, "input_count") == 2
    assert attribute(span, "langfuse.observation.model.name") == "test-embed-model"
    assert json.loads(str(attribute(span, "langfuse.observation.usage_details"))) == {"input": 5}


async def test_rerank_creates_one_span(traced: Traced) -> None:
    answer = json.loads((FIXTURES / "rerank_response.json").read_text())
    gateway = ScriptedGateway([httpx2.Response(200, json=answer | {"model": "test-rerank-model"})])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.rerank(Alias.RERANK, "TEST query", ["TEST a", "TEST b", "TEST c"], CTX)

    (span,) = traced.spans()
    assert span.name == "llm.rerank"
    assert attribute(span, "langfuse.observation.type") == "span"
    _common(span, Alias.RERANK)
    assert metadata(span, "outcome") == "ok"
    assert metadata(span, "attempts") == 1
    assert metadata(span, "document_count") == 3
    # Langfuse drops `model` on spans, so the reported model goes into the metadata.
    assert metadata(span, "reported_model") == "test-rerank-model"


async def test_image_chat_records_the_image_count(traced: Traced) -> None:
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.chat(Alias.VISION, IMAGE_MESSAGES, CTX)

    (span,) = traced.spans()
    assert span.name == "llm.chat"
    _common(span, Alias.VISION)
    assert metadata(span, "image_count") == 1
    _no_image_bytes(span_text(span))


async def test_ocr_creates_one_generation(traced: Traced) -> None:
    gateway = ScriptedGateway([error_response(503), fixture_response("ocr_response.json")])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.ocr(Alias.OCR, PdfDocument(IMAGE_BYTES), CTX)

    (span,) = traced.spans()
    assert span.name == "llm.ocr"
    assert attribute(span, "langfuse.observation.type") == "generation"
    _common(span, Alias.OCR)
    assert metadata(span, "outcome") == "ok"
    assert metadata(span, "attempts") == 2
    assert metadata(span, "media_type") == "application/pdf"
    assert metadata(span, "document_bytes") == len(IMAGE_BYTES)
    assert metadata(span, "page_count") == 2
    assert metadata(span, "pages_processed") == 2
    assert attribute(span, "langfuse.observation.model.name") == "test-ocr-model"
    _no_image_bytes(span_text(span))


async def test_failed_ocr_is_recorded_with_its_error_class(traced: Traced) -> None:
    gateway = ScriptedGateway([httpx2.Response(200, text=f"<html>{ANSWER_SENTINEL}</html>")])
    async with make_client(gateway, tracer=traced.tracer) as client:
        with pytest.raises(ModelRequestError):
            await client.ocr(Alias.OCR, IMAGE, CTX)

    (span,) = traced.spans()
    assert metadata(span, "outcome") == "request_error"
    assert metadata(span, "error_class") == "ModelRequestError"
    assert ANSWER_SENTINEL not in span_text(span)
    _no_image_bytes(span_text(span))


async def test_structured_first_answer_valid_gives_one_generation_under_the_parent(
    traced: Traced,
) -> None:
    gateway = ScriptedGateway([chat_response('{"text": "TEST"}')])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)

    spans = traced.spans()
    (parent,) = [s for s in spans if s.name == "llm.structured"]
    (answer,) = [s for s in spans if s.name == "llm.structured.answer"]
    assert len(spans) == 2
    assert attribute(parent, "langfuse.observation.type") == "span"
    assert attribute(answer, "langfuse.observation.type") == "generation"
    assert answer.parent is not None and answer.parent.span_id == parent.context.span_id
    _common(parent, Alias.EXTRACT)
    _common(answer, Alias.EXTRACT)
    assert metadata(parent, "outcome") == "ok"
    assert metadata(parent, "output_model") == "Answer"
    assert metadata(parent, "answers") == 1
    assert metadata(parent, "repaired") is False
    assert metadata(answer, "answer") == 1
    assert metadata(answer, "correction_version") is None


async def test_structured_retry_gives_two_generations_under_one_parent(traced: Traced) -> None:
    gateway = ScriptedGateway([chat_response("not json"), chat_response('{"text": "TEST"}')])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)

    spans = traced.spans()
    (parent,) = [s for s in spans if s.name == "llm.structured"]
    first, second = sorted(
        (s for s in spans if s.name == "llm.structured.answer"), key=lambda s: s.start_time or 0
    )
    for answer in (first, second):
        assert answer.parent is not None and answer.parent.span_id == parent.context.span_id
        assert answer.context.trace_id == parent.context.trace_id
        assert metadata(answer, "attempts") == 1
    assert metadata(first, "answer") == 1
    assert metadata(first, "outcome") == "invalid_output"
    assert attribute(first, "langfuse.observation.level") == "WARNING"
    assert metadata(first, "error_types") == '["json_invalid"]'
    assert metadata(first, "correction_version") is None
    assert metadata(second, "answer") == 2
    assert metadata(second, "outcome") == "ok"
    assert metadata(second, "correction_version") == "c1"
    assert metadata(parent, "outcome") == "ok"
    assert metadata(parent, "answers") == 2
    assert metadata(parent, "attempts") == 2
    assert metadata(parent, "repaired") is True


async def test_structured_invalid_twice_marks_the_parent_failed(traced: Traced) -> None:
    gateway = ScriptedGateway([chat_response(ANSWER_SENTINEL), chat_response(ANSWER_SENTINEL)])
    async with make_client(gateway, tracer=traced.tracer) as client:
        with pytest.raises(StructuredOutputError):
            await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)

    spans = traced.spans()
    (parent,) = [s for s in spans if s.name == "llm.structured"]
    answers = [s for s in spans if s.name == "llm.structured.answer"]
    assert len(answers) == 2
    assert all(metadata(a, "outcome") == "invalid_output" for a in answers)
    assert metadata(parent, "outcome") == "invalid_output"
    assert metadata(parent, "error_class") == "StructuredOutputError"
    assert attribute(parent, "langfuse.observation.level") == "ERROR"
    assert ANSWER_SENTINEL not in "".join(span_text(s) for s in spans)


async def test_calls_inside_a_run_nest_under_its_span(traced: Traced) -> None:
    # One parent observation per agent run (ADR-0014, ADR-0023): the calls of its steps and
    # tools nest under it without being passed the parent.
    gateway = ScriptedGateway(
        [
            chat_response("TEST answer"),
            chat_response('{"text": "TEST"}'),
            embedding_response({0: [0.1]}),
            chat_response("TEST after"),
        ]
    )
    async with make_client(gateway, tracer=traced.tracer) as client:
        with traced.tracer.run("agent.test", Alias.EXPLAIN, CTX) as run:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
            await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)
            await client.embed(Alias.EMBED, ["TEST"], CTX)
            run.finish(attempts=3, metadata={"steps": 1})
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    spans = traced.spans()
    (parent,) = [s for s in spans if s.name == "agent.test"]
    assert attribute(parent, "langfuse.observation.type") == "span"
    _common(parent, Alias.EXPLAIN)
    assert metadata(parent, "steps") == 1
    first_chat, later_chat = [s for s in spans if s.name == "llm.chat"]
    nested = [
        first_chat,
        *[s for s in spans if s.name in {"llm.structured", "llm.embed"}],
    ]
    for span in nested:
        assert span.parent is not None and span.parent.span_id == parent.context.span_id
    (answer,) = [s for s in spans if s.name == "llm.structured.answer"]
    (structured,) = [s for s in spans if s.name == "llm.structured"]
    assert answer.parent is not None and answer.parent.span_id == structured.context.span_id
    assert later_chat.parent is None


async def test_a_failed_run_is_recorded_with_its_error_class(traced: Traced) -> None:
    with pytest.raises(RuntimeError), traced.tracer.run("agent.test", Alias.EXPLAIN, CTX):
        raise RuntimeError(PROMPT_SENTINEL)

    (span,) = traced.spans()
    assert metadata(span, "error_class") == "RuntimeError"
    assert PROMPT_SENTINEL not in span_text(span)


async def test_another_tracers_run_is_not_a_parent(make_traced: Callable[..., Traced]) -> None:
    outer, inner = make_traced(), make_traced()
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with make_client(gateway, tracer=inner.tracer) as client:
        with outer.tracer.run("agent.test", Alias.EXPLAIN, CTX):
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    (span,) = inner.spans()
    assert span.parent is None


async def test_rejected_call_is_recorded_with_its_error_class_and_attempts(
    traced: Traced,
) -> None:
    gateway = ScriptedGateway(
        [error_response(503), error_response(400, message=f"bad: {PROMPT_SENTINEL}")]
    )
    async with make_client(gateway, tracer=traced.tracer) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert caught.value.attempts == 2
    (span,) = traced.spans()
    _common(span, Alias.EXPLAIN)
    assert metadata(span, "outcome") == "request_error"
    assert metadata(span, "error_class") == "ModelRequestError"
    assert metadata(span, "attempts") == 2
    assert attribute(span, "langfuse.observation.level") == "ERROR"
    assert attribute(span, "langfuse.observation.status_message") == (
        "ModelRequestError: status 400"
    )
    assert PROMPT_SENTINEL not in span_text(span)


async def test_unavailable_call_is_recorded_with_its_error_class(traced: Traced) -> None:
    gateway = ScriptedGateway(
        [httpx2.ConnectError(PROMPT_SENTINEL), error_response(500), error_response(429)]
    )
    async with make_client(gateway, tracer=traced.tracer) as client:
        with pytest.raises(ModelUnavailableError):
            await client.embed(Alias.EMBED, [PROMPT_SENTINEL], CTX)

    (span,) = traced.spans()
    assert metadata(span, "outcome") == "unavailable"
    assert metadata(span, "error_class") == "ModelUnavailableError"
    assert metadata(span, "attempts") == 3
    assert PROMPT_SENTINEL not in span_text(span)


async def test_unexpected_exception_is_recorded_by_class_only(traced: Traced) -> None:
    class SurpriseError(Exception):
        pass

    gateway = ScriptedGateway([SurpriseError(PROMPT_SENTINEL)])
    async with make_client(gateway, tracer=traced.tracer) as client:
        with pytest.raises(SurpriseError):
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    (span,) = traced.spans()
    assert metadata(span, "outcome") == "error"
    assert metadata(span, "error_class") == "SurpriseError"
    assert PROMPT_SENTINEL not in span_text(span)


async def _call_every_method(traced: Traced) -> list[ReadableSpan]:
    """Chat, image chat, structured with a retry, image structured, embed, rerank and OCR, each
    with sentinels in and out."""
    ocr_answer = json.loads((FIXTURES / "ocr_response.json").read_text())
    ocr_answer["pages"][0]["markdown"] = ANSWER_SENTINEL
    gateway = ScriptedGateway(
        [
            chat_response(ANSWER_SENTINEL),
            chat_response(ANSWER_SENTINEL),
            chat_response(f"{{'text': {ANSWER_SENTINEL}"),
            chat_response(f'{{"text": "{ANSWER_SENTINEL}"}}'),
            chat_response(f'{{"text": "{ANSWER_SENTINEL}"}}'),
            embedding_response({0: [0.1, 0.2]}),
            fixture_response("rerank_response.json"),
            httpx2.Response(200, json=ocr_answer),
        ]
    )
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
        await client.chat(Alias.VISION, IMAGE_MESSAGES, CTX)
        await client.structured(Alias.EXTRACT, MESSAGES, Answer, CTX)
        await client.structured(Alias.VISION, IMAGE_MESSAGES, Answer, CTX)
        await client.embed(Alias.EMBED, [PROMPT_SENTINEL], CTX)
        await client.rerank(Alias.RERANK, PROMPT_SENTINEL, ["TEST a", "TEST b", "TEST c"], CTX)
        await client.ocr(Alias.OCR, IMAGE, CTX)
    return traced.spans()


async def test_content_off_keeps_text_out_of_every_span(traced: Traced) -> None:
    spans = await _call_every_method(traced)

    assert len(spans) == 10
    exported = "".join(span_text(s) for s in spans)
    assert PROMPT_SENTINEL not in exported
    assert ANSWER_SENTINEL not in exported
    _no_image_bytes(exported)
    assert not any(attribute(s, "langfuse.observation.input") for s in spans)
    assert not any(attribute(s, "langfuse.observation.output") for s in spans)


async def test_content_on_records_input_and_output(make_traced: Callable[..., Traced]) -> None:
    spans = await _call_every_method(make_traced(content=True))

    by_name = {s.name: s for s in spans if s.name in ("llm.embed", "llm.rerank", "llm.ocr")}
    chats = [s for s in spans if s.name == "llm.chat"]
    parents = [s for s in spans if s.name == "llm.structured"]
    answers = [s for s in spans if s.name == "llm.structured.answer"]
    for span in [*chats, *parents, *answers, by_name["llm.embed"], by_name["llm.rerank"]]:
        assert PROMPT_SENTINEL in str(attribute(span, "langfuse.observation.input"))
    for span in [*chats, *parents, *answers, by_name["llm.ocr"]]:
        assert ANSWER_SENTINEL in str(attribute(span, "langfuse.observation.output"))
    # Images and documents are described, never sent along, even with content on.
    described = [{"media_type": "image/png", "bytes": len(IMAGE_BYTES)}]
    with_images = [
        s
        for s in [*chats, *parents, *answers]
        if "images" in str(attribute(s, "langfuse.observation.input"))
    ]
    assert {s.name for s in with_images} == {"llm.chat", "llm.structured", "llm.structured.answer"}
    for span in with_images:
        traced_input = json.loads(str(attribute(span, "langfuse.observation.input")))
        assert traced_input[0]["images"] == described
    ocr_input = json.loads(str(attribute(by_name["llm.ocr"], "langfuse.observation.input")))
    assert ocr_input == {"document": {"media_type": "image/png", "bytes": len(IMAGE_BYTES)}}
    _no_image_bytes("".join(span_text(s) for s in spans))


async def test_only_the_clients_spans_are_exported(make_traced: Callable[..., Traced]) -> None:
    # Taken before the tracer exists: the SDK replaces the global provider unless given its own.
    global_provider = otel_trace.get_tracer_provider()
    traced = make_traced()
    # A span from another instrumentation, carrying a gen_ai attribute that the SDK's default
    # filter would export, on the tracer's own provider and on the global one.
    for provider in (traced.tracer._provider, global_provider):
        other = provider.get_tracer("opentelemetry.instrumentation.httpx")
        with other.start_as_current_span("GET") as span:
            span.set_attribute("gen_ai.system", "TEST")
    gateway = ScriptedGateway([chat_response("TEST")])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert [s.name for s in traced.spans()] == ["llm.chat"]
    assert otel_trace.get_tracer_provider() is global_provider


def test_no_opentelemetry_instrumentation_is_installed() -> None:
    names = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
    assert not [n for n in names if n.startswith("opentelemetry-instrumentation")]


async def test_langfuse_debug_logging_never_carries_content(
    make_traced: Callable[..., Traced], monkeypatch: pytest.MonkeyPatch
) -> None:
    """LANGFUSE_DEBUG makes the SDK log every span in full; the tracer keeps that logger at
    INFO, so even with content on the text stays out of the logs."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    configure_logging("DEBUG")
    buffer = io.StringIO()
    (handler,) = root.handlers
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(buffer)
    monkeypatch.setenv("LANGFUSE_DEBUG", "true")
    try:
        await _call_every_method(make_traced(content=True))
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)

    assert logging.getLogger("langfuse").getEffectiveLevel() >= logging.WARNING
    assert PROMPT_SENTINEL not in buffer.getvalue()
    assert ANSWER_SENTINEL not in buffer.getvalue()


async def test_tracing_prints_nothing(
    make_traced: Callable[..., Traced], capfd: pytest.CaptureFixture[str]
) -> None:
    traced = make_traced(content=True)
    gateway = ScriptedGateway([chat_response(ANSWER_SENTINEL)])
    async with make_client(gateway, tracer=traced.tracer) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert len(traced.spans()) == 1
    assert capfd.readouterr() == ("", "")
