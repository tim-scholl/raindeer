"""What the What if eval keeps of each estimate the model wrote (task 11.8): its `benefit` and
`month`, read from the answer's structured call as it passes through the client's transport, so
the metrics can check the engines' coverage again without the agent exposing what it wrote."""

import json
from typing import Any

import httpx2

from raindeer.evals.what_if.runs import WrittenEstimate
from raindeer.evals.what_if.written import CaseTally

ESTIMATE: dict[str, Any] = {
    "subject": "TEST Toimeentulotuki joulukuussa",
    "unit": "eur_per_month",
    "amount": "100.00",
    "benefit": "toimeentulotuki",
    "month": "2026-12-01",
    "inputs": [
        {"name": "a", "value": "100.00", "unit": "eur_per_month", "source": {"type": "message"}}
    ],
    "steps": [
        {
            "name": "b",
            "operation": "maximum",
            "operands": ["a", "a"],
            "places": None,
            "result": "100.00",
            "unit": "eur_per_month",
        }
    ],
    "assumptions": [],
}
CLAIM = {"kind": "calculation", "parts": [{"type": "text", "text": "TEST Ero."}], "cites": ["S1"]}


def _completion(content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def _body(schema: str | None, model: str = "raindeer-scenario") -> dict[str, Any]:
    body: dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": "TEST"}]}
    if schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": schema}}
    return body


async def _send(tally: CaseTally, answers: list[str], bodies: list[dict[str, Any]]) -> None:
    replies = iter(answers)

    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=_completion(next(replies)))

    async with httpx2.AsyncClient(
        transport=tally.transport(httpx2.MockTransport(answer))
    ) as client:
        for body in bodies:
            await client.post("http://gateway.test/v1/chat/completions", json=body)


async def test_each_written_estimates_benefit_and_month_is_kept() -> None:
    tally = CaseTally()
    unnamed = {**ESTIMATE, "benefit": None, "month": None}
    written = json.dumps({"claims": [CLAIM], "estimates": [ESTIMATE, unnamed]})

    await _send(tally, [written], [_body("ModelWhatIfAnswer")])

    assert tally.written == [
        WrittenEstimate(benefit="toimeentulotuki", month="2026-12-01"),
        WrittenEstimate(benefit=None, month=None),
    ]
    assert tally.usage.as_json()["raindeer-scenario"]["calls"] == 1


async def test_an_invalid_answer_is_skipped_and_its_corrected_one_kept() -> None:
    tally = CaseTally()
    valid = json.dumps({"claims": [CLAIM], "estimates": [ESTIMATE]})
    bodies = [_body("ModelWhatIfAnswer"), _body("ModelWhatIfAnswer")]

    await _send(tally, ["{not json", valid], bodies)

    assert tally.written == [WrittenEstimate(benefit="toimeentulotuki", month="2026-12-01")]


async def test_other_calls_write_no_estimate() -> None:
    tally = CaseTally()
    looks_alike = json.dumps({"claims": [CLAIM], "estimates": [ESTIMATE]})
    bodies = [_body(None), _body("Judgement", model="raindeer-verify"), _body("ModelRoute")]

    await _send(tally, [looks_alike] * 3, bodies)

    assert tally.written == []
