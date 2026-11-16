"""What the What if eval reads off a turn's model calls (task 11.8): the calls and tokens per alias,
and the `benefit` and `month` of each estimate the answer's structured call wrote.

The agent keeps only each estimate's fate (`EstimateOutcome`), not what the model wrote; the
metrics check the engines' coverage again on the written `benefit` and `month` (L7), so a fault
in the agent's own check can't pass unseen. They are read from the answer as it passes the
client's transport: the first answer to a `ModelWhatIfAnswer` request that validates, as the
client takes it (an invalid one is sent back once and answered again). A replay passes the
recorded answers, so it reads the same.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2
from pydantic import ValidationError

from raindeer.agents.what_if import ModelWhatIfAnswer
from raindeer.evals.agents.usage import CountingTransport, UsageTally
from raindeer.evals.what_if.runs import WrittenEstimate


@dataclass
class CaseTally:
    """One case's turn: its calls and tokens, and the estimates its answer wrote."""

    usage: UsageTally = field(default_factory=UsageTally)
    written: list[WrittenEstimate] = field(default_factory=list)
    # Whether the answer's structured call has been read.
    answered: bool = False

    def transport(self, inner: httpx2.AsyncBaseTransport) -> httpx2.AsyncBaseTransport:
        """`inner` with the tally reading what passes it."""
        return CountingTransport(_WrittenTransport(inner, self), self.usage)


class _WrittenTransport(httpx2.AsyncBaseTransport):
    def __init__(self, inner: httpx2.AsyncBaseTransport, tally: CaseTally) -> None:
        self._inner = inner
        self._tally = tally

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        asks = _asks_for_the_answer(await request.aread())
        response = await self._inner.handle_async_request(request)
        if asks and not self._tally.answered and response.is_success:
            await response.aread()
            answer = _answer(response.content)
            if answer is not None:
                self._tally.answered = True
                self._tally.written.extend(
                    WrittenEstimate(benefit=e.benefit, month=e.month) for e in answer.estimates
                )
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def _asks_for_the_answer(body: bytes) -> bool:
    try:
        parsed: Any = json.loads(body)
    except ValueError:
        return False
    if not isinstance(parsed, dict):
        return False
    response_format = parsed.get("response_format")
    if not isinstance(response_format, dict):
        return False
    schema = response_format.get("json_schema")
    return isinstance(schema, dict) and schema.get("name") == ModelWhatIfAnswer.__name__


def _answer(content: bytes) -> ModelWhatIfAnswer | None:
    """The answer's message as the client validates it; None when it doesn't."""
    try:
        parsed: Any = json.loads(content)
        message = parsed["choices"][0]["message"]["content"] or ""
        return ModelWhatIfAnswer.model_validate_json(message)
    except (ValueError, KeyError, IndexError, TypeError, ValidationError):
        return None
