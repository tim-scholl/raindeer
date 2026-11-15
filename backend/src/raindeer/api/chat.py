"""POST /v1/chat and the chat threads (ADR-0023, task 7.13).

A chat turn answers as a server-sent event stream in the framing of the Vercel AI SDK's UI
message stream (protocol v1, header `x-vercel-ai-ui-message-stream: v1`): one JSON part per
`data:` line, then `data: [DONE]`. Answers are verified before they are shown (AGENTS.md rule
7), so the stream carries progress and the whole answer, never model tokens. The parts, in
order:

- `start` with the assistant message's id;
- `data-user-message` (transient) with the stored question's id and its thread;
- `data-status` (transient, one id, so the client replaces it): thinking, searching, checking;
- `data-tool` per tool call: its name and the objects it returned (the cards are the answer's);
- `data-answer` with the verified answer, then `finish`;
- or, from any point, `error` with a fixed code, which ends the turn.

`agent` names the agent that answers (ADR-0033): the chat agent, or the What if assistant
(`agents.what_if`, task 11.6). Both answer on this stream with the same parts and failure codes.

The question is stored before the stream starts, so a refusal is an HTTP status. The turn then
runs in a task of its own and the response reads its parts: a client that goes away doesn't
cancel it, and a retry with the same `Idempotency-Key` replays the recorded outcome (409 while
it runs). A turn whose process died has no outcome; after `TURN_TIMEOUT` its key replays as
`agent_failed`.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any, Final, Literal
from uuid import UUID, uuid5

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ConfigDict, Field, RootModel, TypeAdapter

from raindeer.agents import what_if
from raindeer.agents.chat import ChatEvents, ChatModels, ChatTurn, run_turn
from raindeer.api.commands import NOT_IMPLEMENTED_RESPONSE, error_status
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import (
    HELSINKI,
    Actor,
    CommandError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    dispatch,
)
from raindeer.commands.post_chat_message import ChatContextType, PostChatMessage
from raindeer.db.repositories import ChatMessageRepository, EventRepository
from raindeer.domain.chat import (
    ChatAgent,
    ChatAnswerContent,
    ChatErrorCode,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.findings import Identifier
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef
from raindeer.queries._view import ViewModel, ViewNotFoundError, open_view
from raindeer.queries.chat import (
    ChatAnswer,
    ChatThreadDetail,
    ChatThreadsView,
    answer_view,
    load_thread,
    load_threads,
)

logger = structlog.get_logger(__name__)

# Longer than a turn takes with its retries (a loop of six steps, the claims, six judges).
TURN_TIMEOUT: Final = timedelta(minutes=5)
# A clean shutdown waits this long for the turns still running.
SHUTDOWN_GRACE_SECONDS: Final = 30.0
# Turns whose client went away still run to their end; held here so they aren't collected.
_RUNNING: set[asyncio.Task[None]] = set()

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
}
_DETAIL_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_RESPONSES,
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
}

router = APIRouter(prefix="/v1/chat", tags=["chat"], responses=_RESPONSES)

Signed_in = Annotated[Principal, Depends(get_principal)]
Services = Annotated[CommandServices, Depends(get_command_services)]


def get_chat_models(request: Request) -> ChatModels:
    models: ChatModels = request.app.state.chat_models
    return models


Models = Annotated[ChatModels, Depends(get_chat_models)]

STREAM_HEADERS = {
    "x-vercel-ai-ui-message-stream": "v1",
    "Cache-Control": "no-store",
    # Proxies must pass each part on as it comes.
    "X-Accel-Buffering": "no",
}
DONE = b"data: [DONE]\n\n"


class _Part(ViewModel):
    # Field names follow the AI SDK (camelCase) on the wire; constants are always sent.
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        validate_by_name=True,
        serialize_by_alias=True,
        json_schema_serialization_defaults_required=True,
    )


class StartPart(_Part):
    type: Literal["start"] = "start"
    # The assistant message this turn stores.
    message_id: UUID = Field(alias="messageId")


class UserMessage(ViewModel):
    message_id: UUID
    thread_id: UUID


class UserMessagePart(_Part):
    type: Literal["data-user-message"] = "data-user-message"
    id: Literal["user-message"] = "user-message"
    data: UserMessage
    transient: Literal[True] = True


class StatusUpdate(ViewModel):
    status: ChatStatus


class StatusPart(_Part):
    type: Literal["data-status"] = "data-status"
    id: Literal["status"] = "status"
    data: StatusUpdate
    transient: Literal[True] = True


class ToolResult(ViewModel):
    """A tool call as the client sees it: no arguments, only what it returned of the user's."""

    name: Identifier
    objects: list[ObjectRef]


class ToolPart(_Part):
    type: Literal["data-tool"] = "data-tool"
    # Assigned by the server from the call's position in the turn (as the idempotency keys of
    # command tools are, ADR-0023), never the provider's call id.
    id: Annotated[str, Field(pattern=r"^call-[1-9][0-9]{0,2}$")]
    data: ToolResult


class AnswerPart(_Part):
    type: Literal["data-answer"] = "data-answer"
    id: Literal["answer"] = "answer"
    data: ChatAnswer


class FinishPart(_Part):
    type: Literal["finish"] = "finish"


class ErrorPart(_Part):
    type: Literal["error"] = "error"
    error_text: ChatErrorCode = Field(alias="errorText")


ChatStreamPart = Annotated[
    StartPart | UserMessagePart | StatusPart | ToolPart | AnswerPart | FinishPart | ErrorPart,
    Field(discriminator="type"),
]


class ChatStreamEvent(RootModel[ChatStreamPart]):
    """One `data:` line of the chat stream, for the API schema."""


_PART: TypeAdapter[ChatStreamPart] = TypeAdapter(ChatStreamPart)


def encode_part(part: ChatStreamPart) -> bytes:
    """One server-sent event; compact JSON never contains a line break."""
    return b"data: " + _PART.dump_json(part, by_alias=True) + b"\n\n"


async def encode_stream(parts: AsyncIterable[ChatStreamPart]) -> AsyncIterator[bytes]:
    async for part in parts:
        yield encode_part(part)
    yield DONE


class EventStreamResponse(StreamingResponse):
    media_type = "text/event-stream"

    def __init__(self, parts: AsyncIterable[ChatStreamPart]) -> None:
        super().__init__(encode_stream(parts), headers=STREAM_HEADERS)


class _EventStreamSchema(JSONResponse):
    """Only for the API schema: FastAPI puts the response model under this media type. The
    route returns an EventStreamResponse, which FastAPI passes through. (FastAPI's own SSE
    routes can't answer an error status before the stream starts.)"""

    media_type = "text/event-stream"


@router.post(
    "",
    operation_id="post_chat",
    response_class=_EventStreamSchema,
    response_model=ChatStreamEvent,
    response_description="One part per `data:` line, then `data: [DONE]` (AI SDK UI message "
    "stream v1; examples in docs/api/examples/)",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Thread or context object not found"},
        status.HTTP_409_CONFLICT: {"description": "Idempotency conflict"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid body, or `context_mismatch`, `agent_mismatch` (a thread keeps "
            "its agent) or `context_not_allowed` (a What if thread has no context) in `detail`"
        },
        # Published while the What if agent's turn was to come (task 11.3); left in the schema,
        # which only task 11.3 of phase 11 regenerates.
        **NOT_IMPLEMENTED_RESPONSE,
    },
)
async def post_chat(
    body: PostChatMessage,
    idempotency_key: Annotated[UUID, Header()],
    principal: Signed_in,
    services: Services,
    models: Models,
) -> EventStreamResponse:
    user_id = principal.user_id
    correlation_id = new_id()
    try:
        result = await dispatch(
            services,
            "post_chat_message",
            body,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
    except InvalidInputError as error:
        detail = [{"loc": ["body", *e["loc"]], "type": e["type"]} for e in error.errors]
        raise HTTPException(error_status(error), detail=detail) from None
    except CommandError as error:
        raise HTTPException(error_status(error), detail=error.code) from None
    if result.replayed:
        return EventStreamResponse(_replay(await _stored_turn(services, user_id, result)))
    question = await _question(services, user_id, result)
    turn = ChatTurn(
        user_id=user_id,
        question_id=question.id,
        message_id=new_id(),
        correlation_id=correlation_id,
        locale=body.locale,
        today=services.clock.now().astimezone(HELSINKI).date(),
    )
    parts: asyncio.Queue[ChatStreamPart | None] = asyncio.Queue()
    parts.put_nowait(StartPart(messageId=turn.message_id))
    parts.put_nowait(_user_message(question))
    task = asyncio.create_task(_run(services, models, turn, parts, question.agent))
    _RUNNING.add(task)
    task.add_done_callback(_RUNNING.discard)
    return EventStreamResponse(_drain(parts))


async def _run(
    services: CommandServices,
    models: ChatModels,
    turn: ChatTurn,
    parts: asyncio.Queue[ChatStreamPart | None],
    agent: ChatAgent,
) -> None:
    """Run the turn of the thread's agent and put its parts; the last is None. Never raises: the
    turn has no caller."""

    async def on_status(value: ChatStatus) -> None:
        parts.put_nowait(StatusPart(data=StatusUpdate(status=value)))

    async def on_tool(call: ChatToolCall) -> None:
        parts.put_nowait(
            ToolPart(
                id=f"call-{call.position}",
                data=ToolResult(name=call.name, objects=list(call.objects)),
            )
        )

    try:
        events = ChatEvents(status=on_status, tool=on_tool)
        if agent is ChatAgent.WHAT_IF:
            outcome = (await what_if.run_turn(services, models, turn, events)).outcome
        else:
            outcome = (await run_turn(services, models, turn, events)).outcome
        if isinstance(outcome, ChatFailure):
            parts.put_nowait(ErrorPart(errorText=outcome.error))
        else:
            # The stored answer: its section citations have their ids now.
            async with open_view(services, turn.user_id) as view:
                stored = await view.repo(ChatMessageRepository).get(turn.message_id)
                assert stored is not None and isinstance(stored.content, ChatAnswerContent)
                answer = await answer_view(view, stored.content)
            parts.put_nowait(AnswerPart(data=answer))
            parts.put_nowait(FinishPart())
    except Exception as error:
        # The error's type only: a validation error's message can quote case-file values.
        logger.error(
            "chat.turn_crashed",
            error_type=type(error).__name__,
            correlation_id=str(turn.correlation_id),
        )
        parts.put_nowait(ErrorPart(errorText=ChatErrorCode.AGENT_FAILED))
    finally:
        parts.put_nowait(None)


async def finish_running_turns(timeout: float) -> None:
    """On shutdown: give the turns still running up to `timeout` seconds to record their outcome
    before the model client and the engine close."""
    if _RUNNING:
        await asyncio.wait(set(_RUNNING), timeout=timeout)


async def _drain(parts: asyncio.Queue[ChatStreamPart | None]) -> AsyncIterator[ChatStreamPart]:
    while (part := await parts.get()) is not None:
        yield part


@dataclass(frozen=True)
class _StoredTurn:
    question: ChatMessage
    answer: ChatMessage | None
    answer_view: ChatAnswer | None


async def _question(services: CommandServices, user_id: UUID, result: CommandResult) -> ChatMessage:
    (ref,) = result.objects
    async with open_view(services, user_id) as view:
        question = await view.repo(ChatMessageRepository).get(ref.id)
    assert question is not None
    return question


async def _stored_turn(
    services: CommandServices, user_id: UUID, result: CommandResult
) -> _StoredTurn:
    """The turn an earlier request with this key started. Raises HTTPException 409 while it
    runs."""
    (ref,) = result.objects
    async with open_view(services, user_id) as view:
        messages = view.repo(ChatMessageRepository)
        question = await messages.get(ref.id)
        asked = await EventRepository(view.session, user_id).get(result.event_id)
        assert question is not None and asked is not None
        turn = await messages.of_turn(question.thread_id, asked.correlation_id)
        answer = next((m for m in turn if m.role is ChatRole.ASSISTANT), None)
        content = None if answer is None else answer.content
        view_ = await answer_view(view, content) if isinstance(content, ChatAnswerContent) else None
    if answer is None and services.clock.now() - question.created_at < TURN_TIMEOUT:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="turn_running")
    return _StoredTurn(question, answer, view_)


async def _replay(stored: _StoredTurn) -> AsyncIterator[ChatStreamPart]:
    """A finished turn as `start`, `data-user-message`, `data-answer`, `finish`; a failed one,
    or one that never finished, as `start`, `data-user-message`, `error` (ADR-0023)."""
    answer = stored.answer
    # A turn that never finished has no message; its id is derived, so every replay names it.
    message_id = uuid5(stored.question.id, "unfinished") if answer is None else answer.id
    yield StartPart(messageId=message_id)
    yield _user_message(stored.question)
    if stored.answer_view is not None:
        yield AnswerPart(data=stored.answer_view)
        yield FinishPart()
        return
    content = None if answer is None else answer.content
    error = content.error if isinstance(content, ChatFailure) else ChatErrorCode.AGENT_FAILED
    yield ErrorPart(errorText=error)


def _user_message(question: ChatMessage) -> UserMessagePart:
    return UserMessagePart(data=UserMessage(message_id=question.id, thread_id=question.thread_id))


@router.get("/threads", operation_id="list_chat_threads")
async def list_chat_threads(
    principal: Signed_in,
    services: Services,
    context_type: ChatContextType | None = None,
    context_id: UUID | None = None,
    agent: ChatAgent | None = None,
) -> ChatThreadsView:
    # Both filters or neither: the threads started on one object.
    if (context_type is None) != (context_id is None):
        detail = [
            {
                "loc": ["query", "context_id" if context_id is None else "context_type"],
                "type": "missing",
            }
        ]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)
    context = (
        None
        if context_type is None or context_id is None
        else ObjectRef(type=context_type, id=context_id)
    )
    try:
        async with open_view(services, principal.user_id) as view:
            return await load_threads(view, context, agent)
    except ViewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None


@router.get("/threads/{thread_id}", operation_id="get_chat_thread", responses=_DETAIL_RESPONSES)
async def get_chat_thread(
    thread_id: UUID, principal: Signed_in, services: Services
) -> ChatThreadDetail:
    try:
        async with open_view(services, principal.user_id) as view:
            return await load_thread(view, thread_id)
    except ViewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None
