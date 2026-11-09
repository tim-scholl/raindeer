"""The tokens an agent eval run used, per alias, as the gateway's answers report them (task 7.16).

`CountingTransport` sits between a client and its replay transport, so a recording counts what the
gateway answered and its replay counts the same answers again: the tally is part of what a replay
reproduces. The spend in USD is estimated from these counts and the prices in
`docs/local-environment.md`, not read from the gateway.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx2


@dataclass
class AliasUsage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class UsageTally:
    by_alias: dict[str, AliasUsage] = field(default_factory=dict)

    def add(self, alias: str, usage: Mapping[str, Any] | None) -> None:
        """One call; `usage` is the answer's `usage` object, None when it had none."""
        found = self.by_alias.setdefault(alias, AliasUsage())
        found.calls += 1
        if usage is not None:
            found.prompt_tokens += _count(usage.get("prompt_tokens"))
            found.completion_tokens += _count(usage.get("completion_tokens"))

    def as_json(self) -> dict[str, dict[str, int]]:
        return {
            alias: {
                "calls": u.calls,
                "prompt_tokens": u.prompt_tokens,
                "completion_tokens": u.completion_tokens,
            }
            for alias, u in sorted(self.by_alias.items())
        }


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0


class CountingTransport(httpx2.AsyncBaseTransport):
    """Counts every call by the alias in its body, and the tokens of each successful answer."""

    def __init__(self, inner: httpx2.AsyncBaseTransport, tally: UsageTally) -> None:
        self._inner = inner
        self._tally = tally

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        alias = _alias(await request.aread())
        response = await self._inner.handle_async_request(request)
        if alias is None:
            return response
        usage = None
        if response.is_success:
            await response.aread()
            usage = _usage(response.content)
        self._tally.add(alias, usage)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def _alias(body: bytes) -> str | None:
    try:
        parsed = json.loads(body)
    except ValueError:
        return None
    alias = parsed.get("model") if isinstance(parsed, dict) else None
    return alias if isinstance(alias, str) else None


def _usage(content: bytes) -> Mapping[str, Any] | None:
    try:
        parsed = json.loads(content)
    except ValueError:
        return None
    usage = parsed.get("usage") if isinstance(parsed, dict) else None
    return usage if isinstance(usage, dict) else None
