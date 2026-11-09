"""A model gateway for chat turns, and Aleksi's case file to ask about (task 7.13).

The gateway answers each alias as the chat agent calls it, so a test plays a whole turn: the
scope check, the tool loop and the claims, and one judge call per claim. No live model calls.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx2
from pydantic import SecretStr

from agents.agent_support import completion
from corpus.fakes import FakeEmbedder, FakeReranker
from raindeer.agents.chat import ChatModels
from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import DeadlineStatus
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline

type Step = dict[str, Any] | Callable[[list[dict[str, Any]]], dict[str, Any]]

# --- a model gateway that answers by alias --------------------------------------------------------


@dataclass
class Gateway:
    """The scope check answers `route`; the explain alias plays `steps` in order (the tool loop,
    then the claims); each judge call answers by a word in its statement: TUKEE supported,
    anything else unsupported. `status` answers every explain call with that HTTP status."""

    steps: list[Step]
    route: dict[str, Any] = field(default_factory=lambda: {"in_scope": True, "referral": None})
    bodies: list[dict[str, Any]] = field(default_factory=list)
    status: int = 200

    def client(self) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=DEFAULT_EXTERNAL_ALIASES,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        if body["model"] == Alias.SMALL.value:
            return httpx2.Response(200, json=completion(json.dumps(self.route)))
        if body["model"] == Alias.VERIFY.value:
            statement = body["messages"][2]["content"]
            supported = "TUKEE" in statement
            verdict = {
                "verdict": "supported" if supported else "unsupported",
                "reason": "stated" if supported else "not_stated",
            }
            return httpx2.Response(200, json=completion(json.dumps(verdict)))
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "TEST"}})
        step = self.steps.pop(0)
        return httpx2.Response(200, json=step(body["messages"]) if callable(step) else step)

    def calls(self, alias: Alias) -> list[dict[str, Any]]:
        return [body for body in self.bodies if body["model"] == alias.value]


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def claims(*written: dict[str, Any]) -> dict[str, Any]:
    return completion(json.dumps({"claims": list(written)}))


def in_view(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """The object in view as the model read it: the first message after the system text."""
    loaded: dict[str, Any] = json.loads(messages[1]["content"])
    return loaded


def tool_results(messages: list[dict[str, Any]]) -> list[Any]:
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


# --- the case file -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Aleksi:
    user_id: UUID
    decision_id: UUID
    deadline_id: UUID


async def seed_aleksi(services: CommandServices) -> Aleksi:
    """Aleksi's case file: his proposed appeal deadline and the decision it comes from."""
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")
    async with open_view(services, user_id) as view:
        timeline = await load_timeline(view)
    (deadline,) = [
        e for e in timeline.entries if e.kind == "deadline" and e.status is DeadlineStatus.PROPOSED
    ]
    assert deadline.source_decision_id is not None
    return Aleksi(user_id, deadline.source_decision_id, deadline.id)


def chat_models(gateway: Gateway) -> ChatModels:
    return ChatModels(llm=gateway.client(), embedder=FakeEmbedder(), reranker=FakeReranker())
