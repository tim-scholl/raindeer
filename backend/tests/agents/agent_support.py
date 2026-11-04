"""Helpers for the agent runtime tests: a scripted model gateway, a client on it, and a run.

The gateway answers each chat request with the next scripted completion, so a test plays the
model step by step (task 7.6: no live model calls). Every alias is external, as on the hosted
mappings, so the egress guard checks every message the runtime builds.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import httpx2
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.agents.handles import Handles
from raindeer.agents.runtime import AgentRun
from raindeer.agents.tools import Tool, ToolContext
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.db.repositories import ChatMessageRepository, EventRepository, UserKeyRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage, Event
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import CallContext
from raindeer.security.crypto import FieldCipher, event_payload_hash
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.memory import InMemoryDocumentStore

NOW = datetime(2026, 10, 4, 9, 0, tzinfo=UTC)
AS_OF = date(2026, 10, 4)
TEST_PROVIDER = EnvKeyProvider(b"\x24" * 32)
PROMPT = CallContext(prompt_name="test_agent", prompt_version="v1")


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value


def tool_call(
    name: str, arguments: dict[str, Any] | str, call_id: str = "call_a"
) -> dict[str, Any]:
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": raw}}


def completion(
    text: str | None = None,
    *,
    calls: list[dict[str, Any]] | None = None,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": message,
                "finish_reason": finish_reason or ("tool_calls" if calls else "stop"),
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


@dataclass
class ScriptedModel:
    """The model's completions in order; records each request body. A completion may be a
    function of the request's messages, to answer with a handle a tool returned. `before_answer`
    runs as each request arrives, e.g. to check that no transaction is open."""

    completions: list[dict[str, Any] | Callable[[list[dict[str, Any]]], dict[str, Any]]]
    bodies: list[dict[str, Any]] = field(default_factory=list)
    before_answer: Callable[[], None] | None = None

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        if self.before_answer is not None:
            self.before_answer()
        if not self.completions:
            raise AssertionError("the model was asked once more than scripted")
        answer = self.completions.pop(0)
        if callable(answer):
            answer = answer(self.bodies[-1]["messages"])
        return httpx2.Response(200, json=answer)

    def messages(self, request: int) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = self.bodies[request]["messages"]
        return messages


def make_client(model: ScriptedModel, tracer: ModelTracer | None = None) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=model.transport(),
        max_retries=0,
        tracer=tracer,
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )


def unused_services() -> CommandServices:
    """For runs whose tools never touch the database."""
    return CommandServices(
        session_factory=async_sessionmaker(),
        key_provider=TEST_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FixedClock(),
        registry=registry,
    )


def tool_context(
    services: CommandServices,
    user_id: UUID | None = None,
    *,
    turn_id: UUID | None = None,
    embedder: Any = None,
    reranker: Any = None,
) -> ToolContext:
    return ToolContext(
        services=services,
        embedder=embedder,
        reranker=reranker,
        agent="test_agent",
        user_id=user_id or new_id(),
        turn_id=turn_id or new_id(),
        correlation_id=new_id(),
        as_of=AS_OF,
        language=Language.FIN,
        handles=Handles(),
    )


def agent_run(tools: list[Tool[Any]], context: ToolContext, *, step_limit: int = 6) -> AgentRun:
    return AgentRun(
        alias=Alias.SMALL,
        prompt=PROMPT,
        tools=tools,
        context=context,
        step_limit=step_limit,
    )


class CountingSessions:
    """A session factory that counts the sessions open right now: a session from it is open
    from entering its `async with` until leaving it."""

    def __init__(self, inner: async_sessionmaker[AsyncSession]) -> None:
        self.inner = inner
        self.open = 0

    def __call__(self) -> "_CountedSession":
        return _CountedSession(self)


class _CountedSession:
    def __init__(self, sessions: CountingSessions) -> None:
        self._sessions = sessions
        self._session = sessions.inner()

    async def __aenter__(self) -> AsyncSession:
        session = await self._session.__aenter__()
        self._sessions.open += 1
        return session

    async def __aexit__(self, *exc: object) -> None:
        self._sessions.open -= 1
        await self._session.__aexit__(*exc)  # type: ignore[arg-type]


def last_tool_result(messages: list[dict[str, Any]]) -> Any:
    """The JSON of the newest tool message the model was sent."""
    tool = [m for m in messages if m["role"] == "tool"][-1]
    return json.loads(tool["content"])


async def seed_chat_turn(services: CommandServices, user_id: UUID, correlation_id: UUID) -> UUID:
    """A user's question in a new thread, as `post_chat_message` will store it (task 7.13): its
    event carries the turn's correlation id. Returns the thread id."""
    thread_id = new_id()
    async with services.session_factory() as session, session.begin():
        wrapped = await UserKeyRepository(session).get(user_id)
        assert wrapped is not None
        key = TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, user_id)
        event = Event(
            id=new_id(),
            user_id=user_id,
            command="post_chat_message",
            actor_kind=ActorKind.USER,
            actor_id=str(user_id),
            idempotency_key=new_id(),
            payload_hash=event_payload_hash(key, b"{}"),
            correlation_id=correlation_id,
            created_at=NOW,
        )
        await EventRepository(session, user_id).add(event)
        message = ChatMessage(
            id=new_id(),
            user_id=user_id,
            origin_event_id=event.id,
            created_at=NOW,
            updated_at=NOW,
            thread_id=thread_id,
            role=ChatRole.USER,
            content="TEST kysymys",
            status=ChatMessageStatus.COMPLETE,
        )
        await ChatMessageRepository(session, FieldCipher(key, user_id)).add(message)
    return thread_id
