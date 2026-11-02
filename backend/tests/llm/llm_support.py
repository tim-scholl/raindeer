"""Scripted gateway fakes for the LLM client tests: no network, every request recorded."""

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr

from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import CallContext

FIXTURES = Path(__file__).parent / "fixtures"
TEST_KEY = "sk-test-key-not-a-secret"
CTX = CallContext(prompt_name="test.prompt", prompt_version="1", correlation_id="corr-1")

# A reply is a response, or an exception the transport raises instead of answering.
Reply = httpx2.Response | Exception


@dataclass
class Recorded:
    method: str
    path: str
    headers: dict[str, str]
    body: Any


@dataclass
class ScriptedGateway:
    """Answers requests with the scripted replies in order; fails the test if they run out."""

    replies: list[Reply]
    requests: list[Recorded] = field(default_factory=list)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append(
            Recorded(request.method, request.url.path, dict(request.headers), body)
        )
        if not self.replies:
            raise AssertionError(f"unexpected request {request.method} {request.url.path}")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@dataclass
class SleepRecorder:
    delays: list[float] = field(default_factory=list)

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


def make_client(
    gateway: ScriptedGateway,
    *,
    max_retries: int = 2,
    sleep: SleepRecorder | None = None,
    tracer: ModelTracer | None = None,
    # As the committed cassettes were recorded: only raindeer-ocr external.
    external_aliases: frozenset[Alias] = RECORDED_EXTERNAL_ALIASES,
    synthetic_data_only: bool = False,
) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr(TEST_KEY),
        transport=gateway.transport(),
        max_retries=max_retries,
        retry_backoff_seconds=0.5,
        sleep=sleep or SleepRecorder(),
        tracer=tracer,
        external_aliases=external_aliases,
        synthetic_data_only=synthetic_data_only,
    )


@dataclass
class Traced:
    """A tracer that exports to memory instead of Langfuse."""

    tracer: ModelTracer
    exporter: InMemorySpanExporter

    def spans(self) -> list[ReadableSpan]:
        self.tracer.flush()
        return list(self.exporter.get_finished_spans())


def make_tracer(*, content: bool = False) -> Traced:
    exporter = InMemorySpanExporter()
    # The SDK keeps one setup per public key for the whole process, so each tracer gets its own.
    tracer = ModelTracer.create(
        host="http://localhost:3000",
        public_key=SecretStr(f"pk-lf-test-{uuid.uuid4().hex}"),
        secret_key=SecretStr("sk-lf-test-not-a-secret"),
        content=content,
        span_exporter=exporter,
    )
    return Traced(tracer, exporter)


METADATA = "langfuse.observation.metadata."


def metadata(span: ReadableSpan, key: str) -> object:
    return (span.attributes or {}).get(METADATA + key)


def attribute(span: ReadableSpan, key: str) -> object:
    return (span.attributes or {}).get(key)


def span_text(span: ReadableSpan) -> str:
    """Everything a span carries that could hold text: name, attributes, events, status."""
    parts = [span.name, repr(dict(span.attributes or {})), repr(span.status.description)]
    parts += [repr((event.name, dict(event.attributes or {}))) for event in span.events]
    return "\n".join(parts)


def chat_response(
    content: str | None,
    *,
    tool_calls: list[dict[str, Any]] | None = None,
    finish_reason: str | None = None,
) -> httpx2.Response:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1_790_000_000,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": finish_reason or ("tool_calls" if tool_calls else "stop"),
                }
            ],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
        },
    )


def embedding_response(vectors_by_index: dict[int, list[float]]) -> httpx2.Response:
    # Written in the order given, so a test can send them shuffled.
    data = [
        {"object": "embedding", "index": index, "embedding": vector}
        for index, vector in vectors_by_index.items()
    ]
    return httpx2.Response(
        200,
        json={
            "object": "list",
            "data": data,
            "model": "test-embed-model",
            "usage": {"prompt_tokens": 5, "total_tokens": 5},
        },
    )


def fixture_response(name: str, status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, json=json.loads((FIXTURES / name).read_text()))


def budget_exceeded_response() -> httpx2.Response:
    """The gateway's answer once its budget cap is spent (task 7.4)."""
    return fixture_response("budget_exceeded_response.json", status=429)


def error_response(status: int, message: str = "error") -> httpx2.Response:
    return httpx2.Response(
        status, json={"error": {"message": message, "type": "test_error", "code": str(status)}}
    )
