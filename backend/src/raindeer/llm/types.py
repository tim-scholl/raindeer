"""Inputs and results of `LlmClient` calls.

Fields that hold prompt or response text are left out of the reprs, so a result or message that
ends up in a log line or a traceback doesn't carry the text along.
"""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from raindeer.llm.aliases import Alias


@dataclass(frozen=True)
class CallContext:
    """Which prompt a call runs (ADR-0014). Every call takes one, so none goes untraced."""

    prompt_name: str
    prompt_version: str
    correlation_id: str | None = None


type ImageMediaType = Literal["image/png", "image/jpeg"]


@dataclass(frozen=True)
class ImagePart:
    """An image sent with a user message or to OCR, as a base64 data URI (task 2.6)."""

    media_type: ImageMediaType
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class PdfDocument:
    """A PDF sent to OCR, as a base64 data URI (task 2.6)."""

    data: bytes = field(repr=False)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    # Raw JSON as the model wrote it; whether it matches the tool's schema is the caller's check.
    arguments: str = field(repr=False)


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant", "tool"]
    content: str = field(repr=False)
    # Sent after the text. The chat format takes images in user messages only.
    images: tuple[ImagePart, ...] = ()
    # An assistant message sent back in a tool loop: the calls the model made (ADR-0023).
    tool_calls: tuple[ToolCall, ...] = ()
    # A tool message: the provider's id of the call whose result it holds.
    tool_call_id: str | None = None

    def __post_init__(self) -> None:
        if self.images and self.role != "user":
            raise ValueError(f"images can only go with a user message, not a {self.role} message")
        if self.tool_calls and self.role != "assistant":
            raise ValueError("only an assistant message carries tool calls")
        if (self.tool_call_id is not None) != (self.role == "tool"):
            if self.role == "tool":
                raise ValueError("a tool message needs the id of the call it answers")
            raise ValueError("only a tool message answers a call")


@dataclass(frozen=True)
class ToolSpec:
    """A function the model may call; `parameters` gives the arguments' JSON schema."""

    name: str
    description: str
    parameters: type[BaseModel]


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int | None
    completion_tokens: int | None


@dataclass(frozen=True)
class CallResult:
    """What every call reports: the alias, the model the gateway says answered, token usage,
    wall-clock latency including retries, and the number of HTTP requests sent."""

    alias: Alias
    model: str | None
    usage: Usage | None
    latency_seconds: float
    attempts: int


@dataclass(frozen=True)
class ChatResult(CallResult):
    text: str | None = field(repr=False)
    tool_calls: tuple[ToolCall, ...]
    # As the gateway reports it: "stop", "tool_calls", or "length" for an answer cut off at the
    # output limit. None when the response leaves it out.
    finish_reason: str | None = None


@dataclass(frozen=True)
class StructuredResult[T: BaseModel](CallResult):
    output: T = field(repr=False)
    # True when the first answer failed validation and the retry produced `output`.
    repaired: bool


@dataclass(frozen=True)
class EmbedResult(CallResult):
    # One vector per input, in input order.
    vectors: list[list[float]] = field(repr=False)


@dataclass(frozen=True)
class RerankHit:
    index: int
    score: float


@dataclass(frozen=True)
class RerankResult(CallResult):
    # Ordered by score, best first; `index` points into the documents passed in.
    hits: tuple[RerankHit, ...]


@dataclass(frozen=True)
class OcrPage:
    index: int
    markdown: str = field(repr=False)


@dataclass(frozen=True)
class OcrResult(CallResult):
    # In page order. `usage` stays None: OCR reports pages, not tokens.
    pages: tuple[OcrPage, ...]
    pages_processed: int | None
