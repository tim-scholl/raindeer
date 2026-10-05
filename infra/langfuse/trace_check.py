"""Live check of the app's model call tracing (task 2.5, ADR-0014). Needs `just up-full`.

Run from backend/:
    uv run --env-file ../infra/compose/.env python ../infra/langfuse/trace_check.py

Sends one call per `LlmClient` method (chat, structured output with one retry, embed, rerank)
through a fake gateway, so no model is needed. Every prompt and answer carries a sentinel. Traces
go to LANGFUSE_HOST, then are read back through /api/public/v2/observations and checked for
alias, prompt name and version, outcome and correlation id, and for the absence of any sentinel.
Content tracing must be off. Prints no keys.
"""

import asyncio
import base64
import json
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError

import httpx2
from pydantic import BaseModel, SecretStr

from raindeer.config import Settings, is_local_langfuse_host
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import CallContext, Message

SENTINEL = "SENTINEL-trace-check-7f3d"
PROMPT = CallContext(prompt_name="trace_check", prompt_version="v1")
# Observation name -> alias; structured output gives a parent and two answers.
EXPECTED = {
    "llm.chat": Alias.EXPLAIN,
    "llm.structured": Alias.EXTRACT,
    "llm.structured.answer": Alias.EXTRACT,
    "llm.embed": Alias.EMBED,
    "llm.rerank": Alias.RERANK,
}
EXPECTED_COUNT = 6
POLL_SECONDS = 90


class Answer(BaseModel):
    text: str


def _fake_gateway() -> httpx2.MockTransport:
    """Canned answers per route; structured output answers invalid first, then valid."""
    structured_answers = [f"not json {SENTINEL}", json.dumps({"text": f"TEST {SENTINEL}"})]

    def completion(content: str) -> dict[str, Any]:
        return {
            "id": "chatcmpl-trace-check",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "trace-check-fake",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
        }

    def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        match request.url.path:
            case "/v1/chat/completions" if "response_format" in body:
                return httpx2.Response(200, json=completion(structured_answers.pop(0)))
            case "/v1/chat/completions":
                return httpx2.Response(200, json=completion(f"TEST answer {SENTINEL}"))
            case "/v1/embeddings":
                return httpx2.Response(
                    200,
                    json={
                        "object": "list",
                        "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}],
                        "model": "trace-check-fake",
                        "usage": {"prompt_tokens": 4, "total_tokens": 4},
                    },
                )
            case "/v1/rerank":
                return httpx2.Response(
                    200,
                    json={
                        "results": [
                            {"index": 1, "relevance_score": 0.8},
                            {"index": 0, "relevance_score": 0.2},
                        ]
                    },
                )
        return httpx2.Response(404, json={"error": {"message": "unknown route"}})

    return httpx2.MockTransport(handle)


async def _send_calls(tracer: ModelTracer, ctx: CallContext) -> None:
    messages = [Message("system", f"TEST {SENTINEL}"), Message("user", f"TEST {SENTINEL}")]
    client = LlmClient(
        base_url="http://fake-gateway.invalid",
        api_key=SecretStr("not-a-key"),
        transport=_fake_gateway(),
        tracer=tracer,
    )
    async with client:
        await client.chat(Alias.EXPLAIN, messages, ctx)
        await client.structured(Alias.EXTRACT, messages, Answer, ctx)
        await client.embed(Alias.EMBED, [f"TEST {SENTINEL}"], ctx)
        await client.rerank(Alias.RERANK, f"TEST {SENTINEL}", ["TEST a", f"TEST {SENTINEL}"], ctx)


def _read_observations(settings: Settings, since: datetime) -> list[dict[str, Any]]:
    assert settings.langfuse_public_key and settings.langfuse_secret_key
    credentials = (
        f"{settings.langfuse_public_key.get_secret_value()}:"
        f"{settings.langfuse_secret_key.get_secret_value()}"
    )
    query = urllib.parse.urlencode(
        {
            "fields": "core,basic,io,metadata,model,usage",
            "fromStartTime": since.isoformat().replace("+00:00", "Z"),
            "limit": 100,
        }
    )
    request = urllib.request.Request(
        f"{settings.langfuse_host}/api/public/v2/observations?{query}",
        headers={"Authorization": "Basic " + base64.b64encode(credentials.encode()).decode()},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        data: list[dict[str, Any]] = json.load(response)["data"]
    return data


def _problems(observation: dict[str, Any]) -> list[str]:
    name = observation.get("name")
    metadata = observation.get("metadata") or {}
    found = []
    if name not in EXPECTED:
        return [f"unexpected observation {name!r}"]
    if metadata.get("alias") != EXPECTED[name].value:
        found.append(f"alias {metadata.get('alias')!r}")
    if metadata.get("prompt_name") != PROMPT.prompt_name:
        found.append(f"prompt_name {metadata.get('prompt_name')!r}")
    if metadata.get("prompt_version") != PROMPT.prompt_version:
        found.append(f"prompt_version {metadata.get('prompt_version')!r}")
    if observation.get("version") != PROMPT.prompt_version:
        found.append(f"version {observation.get('version')!r}")
    if metadata.get("outcome") not in ("ok", "invalid_output"):
        found.append(f"outcome {metadata.get('outcome')!r}")
    if observation.get("input") not in (None, "", {}) or observation.get("output") not in (
        None,
        "",
        {},
    ):
        found.append("has input or output")
    if SENTINEL in json.dumps(observation):
        found.append("sentinel text in the observation")
    return found


def _summary(observation: dict[str, Any], problems: list[str]) -> str:
    metadata = observation.get("metadata") or {}
    fields = {
        "type": observation.get("type"),
        "alias": metadata.get("alias"),
        "prompt": f"{metadata.get('prompt_name')}/{metadata.get('prompt_version')}",
        "outcome": metadata.get("outcome"),
        "attempts": metadata.get("attempts"),
        "correction": metadata.get("correction_version", "-"),
        "model": observation.get("model"),
        "usage": observation.get("usageDetails"),
    }
    line = f"{'FAIL' if problems else 'ok  '} {observation.get('name'):<22} " + " ".join(
        f"{key}={value}" for key, value in fields.items()
    )
    return line + (f"  <- {'; '.join(problems)}" if problems else "")


def main() -> int:
    settings = Settings()  # type: ignore[call-arg]  # values come from the environment
    tracer = ModelTracer.from_settings(settings)
    if not tracer.enabled or settings.langfuse_host is None:
        print(
            "LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST must be set",
            file=sys.stderr,
        )
        return 1
    if not is_local_langfuse_host(settings.langfuse_host):
        print(f"LANGFUSE_HOST {settings.langfuse_host} is not local; refusing", file=sys.stderr)
        return 1
    if settings.llm_trace_content:
        print(
            "run with RAINDEER_LLM_TRACE_CONTENT=false: this checks traces without content",
            file=sys.stderr,
        )
        return 1

    run_id = f"trace-check-{uuid.uuid4().hex[:12]}"
    ctx = CallContext(PROMPT.prompt_name, PROMPT.prompt_version, correlation_id=run_id)
    since = datetime.now(UTC).replace(microsecond=0)
    asyncio.run(_send_calls(tracer, ctx))
    tracer.shutdown()
    print(f"sent 4 calls, correlation id {run_id}; waiting for Langfuse to ingest them")

    deadline = time.monotonic() + POLL_SECONDS
    observations: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        try:
            everything = _read_observations(settings, since)
        except HTTPError as error:
            print(f"Langfuse refused the read: HTTP {error.code}", file=sys.stderr)
            return 1
        except URLError as error:
            host = settings.langfuse_host
            print(f"Langfuse is not reachable at {host} ({error.reason})", file=sys.stderr)
            return 1
        observations = [
            o for o in everything if (o.get("metadata") or {}).get("correlation_id") == run_id
        ]
        if len(observations) >= EXPECTED_COUNT:
            break
        time.sleep(3)

    failed = len(observations) != EXPECTED_COUNT
    if failed:
        print(f"expected {EXPECTED_COUNT} observations, found {len(observations)}", file=sys.stderr)
    parents = [o["id"] for o in observations if o.get("name") == "llm.structured"]
    answers = [o for o in observations if o.get("name") == "llm.structured.answer"]
    if len(parents) != 1 or any(a.get("parentObservationId") != parents[0] for a in answers):
        failed = True
        print("the structured answers are not both under one parent", file=sys.stderr)
    for observation in sorted(observations, key=lambda o: str(o.get("startTime"))):
        problems = _problems(observation)
        failed = failed or bool(problems)
        print(_summary(observation, problems))
    print("FAILED" if failed else "passed: alias and prompt version present, no content")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
