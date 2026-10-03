"""Scripted gateway fakes for the LLM client tests: no network, every request recorded."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
from pydantic import SecretStr

from raindeer.llm.client import LlmClient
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
    gateway: ScriptedGateway, *, max_retries: int = 2, sleep: SleepRecorder | None = None
) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr(TEST_KEY),
        transport=gateway.transport(),
        max_retries=max_retries,
        retry_backoff_seconds=0.5,
        sleep=sleep or SleepRecorder(),
    )


def chat_response(
    content: str | None, *, tool_calls: list[dict[str, Any]] | None = None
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
                    "finish_reason": "tool_calls" if tool_calls else "stop",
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


def fixture_response(name: str) -> httpx2.Response:
    return httpx2.Response(200, json=json.loads((FIXTURES / name).read_text()))


def error_response(status: int, message: str = "error") -> httpx2.Response:
    return httpx2.Response(
        status, json={"error": {"message": message, "type": "test_error", "code": str(status)}}
    )
