"""A fake gateway whose answers pass every smoke check: it writes the placeholder cassettes.

Task 2.7 has no models, so `evals/fixtures/llm/smoke/` holds cassettes recorded from this fake
through the real runner in record mode, with `outcomes.json` as `just smoke-models --record`
writes it. Their answers say `TEST-placeholder-not-a-live-recording` as the model.

Task 2.8 replaced them with live recordings. Running this script now overwrites those with
placeholders; re-record with `just smoke-models --record` on the owner's machine instead. From
backend/:

    uv run python tests/llm/smoke_fake_gateway.py
"""

import asyncio
import hashlib
import json
import re
from typing import Any

import httpx2
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.llm.aliases import Alias
from raindeer.llm.smoke.cli import CASSETTES_DIR, client_factory, write_outcomes
from raindeer.llm.smoke.runner import run_suite
from raindeer.llm.smoke.suite import load_suite
from raindeer.llm.tracing import ModelTracer

PLACEHOLDER_MODEL = "TEST-placeholder-not-a-live-recording"
SUITE = load_suite()
_NEEDLE = re.compile(r"Tarkistuskoodi on (TEST-[A-Z0-9-]+)\.")

DECISION = {
    "benefit": "asumistuki",
    "monthly_amount_eur": 312.4,
    "period": {"start": "2026-10-01", "end": "2027-09-30"},
    "household_size": 1,
    "appeal_days": 30,
}
APPEAL_ARGUMENTS = {"decision_date": "2026-09-15", "appeal_days": 30}
FINNISH_ANSWER = (
    "Sinulle on myönnetty asumistukea 312,40 euroa kuukaudessa ajalle 1.10.2026-30.9.2027. "
    "Tuessa on otettu huomioon vuokra 780,00 euroa kuukaudessa. Jos et ole tyytyväinen "
    "päätökseen, voit hakea siihen muutosta 30 päivän kuluessa siitä, kun olet saanut sen "
    "tiedoksi. (TEST: paikkamerkkivastaus, ei mallin tuottama.)"
)


def handle(request: httpx2.Request) -> httpx2.Response:
    body: dict[str, Any] = json.loads(request.content)
    if request.url.path == "/v1/chat/completions":
        return _chat(body)
    if request.url.path == "/v1/embeddings":
        return _embeddings(body)
    if request.url.path == "/v1/ocr":
        return _ocr()
    raise AssertionError(f"the fake gateway has no route {request.url.path}")


def _chat(body: dict[str, Any]) -> httpx2.Response:
    user = body["messages"][-1]["content"]
    message: dict[str, Any] = {"role": "assistant", "content": None}
    if "tools" in body:
        message["tool_calls"] = [
            {
                "id": "call_placeholder",
                "type": "function",
                "function": {
                    "name": body["tools"][0]["function"]["name"],
                    "arguments": json.dumps(APPEAL_ARGUMENTS),
                },
            }
        ]
    elif "response_format" in body:
        message["content"] = json.dumps(DECISION, ensure_ascii=False)
    elif isinstance(user, list):  # text and image parts: the vision check
        message["content"] = SUITE.page.code
    elif (needle := _NEEDLE.search(user)) is not None:
        message["content"] = needle.group(1)
    else:
        message["content"] = FINNISH_ANSWER
    prompt_chars = sum(
        len(m["content"]) if isinstance(m["content"], str) else 0 for m in body["messages"]
    )
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-placeholder",
            "object": "chat.completion",
            "created": 1_790_000_000,
            "model": PLACEHOLDER_MODEL,
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
                }
            ],
            # A rough count for the long-context reason, not a tokenizer's.
            "usage": {
                "prompt_tokens": prompt_chars // 3,
                "completion_tokens": 20,
                "total_tokens": prompt_chars // 3 + 20,
            },
        },
    )


def _embeddings(body: dict[str, Any]) -> httpx2.Response:
    data = [
        {"object": "embedding", "index": index, "embedding": _vector(text)}
        for index, text in enumerate(body["input"])
    ]
    return httpx2.Response(
        200,
        json={
            "object": "list",
            "data": data,
            "model": PLACEHOLDER_MODEL,
            "usage": {"prompt_tokens": 12, "total_tokens": 12},
        },
    )


def _vector(text: str) -> list[float]:
    """Deterministic per text; the paraphrase is the anchor nudged, so it scores closest."""
    size = SUITE.aliases[Alias.EMBED].dimension or 0
    if text == SUITE.inputs.embed_paraphrase:
        return [round(v + 0.05, 3) for v in _vector(SUITE.inputs.embed_anchor)]
    return [
        round(int.from_bytes(hashlib.sha256(f"{text}:{i}".encode()).digest()[:2]) / 65535 - 0.5, 3)
        for i in range(size)
    ]


def _ocr() -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "object": "ocr",
            "model": PLACEHOLDER_MODEL,
            "pages": [{"index": 0, "markdown": SUITE.page.text}],
            "usage_info": {"pages_processed": 1},
        },
    )


async def _write_cassettes() -> None:
    settings = Settings(
        # The smoke suite never touches the database; Settings requires a URL all the same.
        database_url=SecretStr("postgresql://unused@localhost/unused"),
        llm_base_url="http://gateway.test",
        llm_api_key=SecretStr("sk-placeholder-key-not-a-secret"),
    )
    factory = client_factory(
        settings,
        "record",
        CASSETTES_DIR,
        tracer=ModelTracer.disabled(),
        inner=httpx2.MockTransport(handle),
    )
    results = await run_suite(SUITE, factory)
    write_outcomes(CASSETTES_DIR, results)
    for result in results:
        check = "-" if result.check is None else result.check.value
        print(f"{result.alias.value:<18} {check:<18} {result.outcome:<6} {result.reason}")
    failed = [r for r in results if r.outcome not in ("pass", "skip")]
    if failed:
        raise SystemExit(f"{len(failed)} case(s) did not pass; the fake gateway needs fixing")


if __name__ == "__main__":
    asyncio.run(_write_cassettes())
