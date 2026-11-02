"""POST /v1/chat and the chat threads (ADR-0023).

A chat turn answers as a server-sent event stream in the framing of the Vercel AI SDK's UI
message stream (protocol v1, header `x-vercel-ai-ui-message-stream: v1`): one JSON part per
`data:` line, then `data: [DONE]`. Answers are verified before they are shown (AGENTS.md rule
7), so the stream carries progress and the whole answer, never model tokens. The parts, in
order:

- `start` with the assistant message's id;
- `data-user-message` (transient) with the stored question's id and its thread;
- `data-status` (transient, one id, so the client replaces it): thinking, searching, checking;
- `data-tool` per tool call: its name and the objects it returned, for object cards;
- `data-answer` with the verified answer, then `finish`;
- or, from any point, `error` with a fixed code, which ends the turn.

The contract is published in task 7.1; the routes answer `not_implemented` until task 7.13.
"""

from collections.abc import AsyncIterable, AsyncIterator
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ConfigDict, Field, RootModel, TypeAdapter

from raindeer.api.commands import NOT_IMPLEMENTED_RESPONSE
from raindeer.api.deps import Principal, get_principal
from raindeer.commands._framework import NotImplementedYetError
from raindeer.commands.post_chat_message import ChatContextType, PostChatMessage
from raindeer.domain.findings import Identifier
from raindeer.domain.refs import ObjectRef
from raindeer.queries._view import ViewModel
from raindeer.queries.chat import ChatAnswer, ChatThreadDetail, ChatThreadsView

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
    **NOT_IMPLEMENTED_RESPONSE,
}
_DETAIL_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_RESPONSES,
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
}

router = APIRouter(prefix="/v1/chat", tags=["chat"], responses=_RESPONSES)

Signed_in = Annotated[Principal, Depends(get_principal)]

STREAM_HEADERS = {
    "x-vercel-ai-ui-message-stream": "v1",
    "Cache-Control": "no-store",
    # Proxies must pass each part on as it comes.
    "X-Accel-Buffering": "no",
}
DONE = b"data: [DONE]\n\n"


class ChatStatus(StrEnum):
    THINKING = "thinking"
    SEARCHING = "searching"
    CHECKING = "checking"


class ChatErrorCode(StrEnum):
    """Why a turn ended without an answer; texts come from the i18n files."""

    AGENT_FAILED = "agent_failed"
    MODEL_UNAVAILABLE = "model_unavailable"
    BUDGET_EXCEEDED = "budget_exceeded"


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
    },
)
async def post_chat(
    body: PostChatMessage, idempotency_key: Annotated[UUID, Header()], _: Signed_in
) -> EventStreamResponse:
    raise NotImplementedYetError("POST /v1/chat lands in task 7.13")


@router.get("/threads", operation_id="list_chat_threads")
async def list_chat_threads(
    _: Signed_in, context_type: ChatContextType | None = None, context_id: UUID | None = None
) -> ChatThreadsView:
    # Both filters or neither: the threads started on one object.
    raise NotImplementedYetError("GET /v1/chat/threads lands in task 7.13")


@router.get("/threads/{thread_id}", operation_id="get_chat_thread", responses=_DETAIL_RESPONSES)
async def get_chat_thread(thread_id: UUID, _: Signed_in) -> ChatThreadDetail:
    raise NotImplementedYetError("GET /v1/chat/threads/{id} lands in task 7.13")
