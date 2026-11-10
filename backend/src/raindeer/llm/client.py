"""`LlmClient`: chat, structured output, embeddings, rerank and OCR over the LiteLLM role
aliases (ADR-0013).

One `openai` SDK client with its own retries off, on one `httpx2` client whose transport is
injected (live, or the record-and-replay transport of task 2.3). Errors are raised outside the
SDK's exception handlers, so they carry neither its message nor its exception as context: both
can quote prompt or response text.
"""

import asyncio
import base64
import json
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from functools import partial
from types import TracebackType
from typing import Literal, Self

import httpx2
import structlog
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, Omit, omit
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionContentPartImageParam,
    ChatCompletionContentPartParam,
    ChatCompletionFunctionToolParam,
    ChatCompletionMessage,
    ChatCompletionMessageFunctionToolCallParam,
    ChatCompletionMessageParam,
)
from openai.types.completion_usage import CompletionUsage
from openai.types.create_embedding_response import CreateEmbeddingResponse
from openai.types.shared_params import ResponseFormatJSONSchema
from pydantic import BaseModel, SecretStr, ValidationError

from raindeer.config import Settings
from raindeer.llm.aliases import APPROVED_EXTERNAL_ALIASES, DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.errors import (
    BUDGET_EXCEEDED,
    EgressRefusedError,
    LlmConfigMissingError,
    ModelRequestError,
    ModelUnavailableError,
    StructuredOutputError,
)
from raindeer.llm.replay import CassetteDirectoryTransport, ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import (
    CallContext,
    ChatResult,
    EmbedResult,
    ImagePart,
    Message,
    OcrPage,
    OcrResult,
    PdfDocument,
    RerankHit,
    RerankResult,
    StructuredResult,
    ToolCall,
    ToolSpec,
    Usage,
)
from raindeer.security.outbound import OutboundText
from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText

logger = structlog.get_logger(__name__)

# The processes that record the demo's agents, each to its own cassette (ADR-0027).
type RecordAs = Literal["api", "worker"]

# 408 and 429 count as unavailable too: a timeout and a temporary limit, both worth a retry
# (task 2.2 Notes, reading ADR-0013's "timeouts").
_TRANSIENT_4XX = frozenset({408, 429})

# Sent after an answer fails validation; the error list leaves out the answer's values.
_CORRECTION = (
    "Your previous answer did not match the required JSON schema. Validation errors:\n"
    "{errors}\n"
    "Answer again with only a JSON object that matches the schema."
)
# Recorded on the retry's trace, so a trace shows which correction text it used. A new
# wording gets a new version (task 2.5).
_CORRECTION_VERSION = "c1"

type Sleep = Callable[[float], Awaitable[None]]


class _RerankItem(BaseModel):
    index: int
    relevance_score: float


class _RerankResponse(BaseModel):
    # LiteLLM's rerank answer; `model` only if the gateway reports one (v1.103.0 doesn't, task 5.5).
    model: str | None = None
    results: list[_RerankItem]


class _OcrPage(BaseModel):
    index: int
    markdown: str


class _OcrUsage(BaseModel):
    pages_processed: int | None = None


class _OcrResponse(BaseModel):
    # The fields of LiteLLM's `OCRResponse` (v1.103.0) that the client reads.
    model: str | None = None
    pages: list[_OcrPage]
    usage_info: _OcrUsage | None = None


class LlmClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr,
        transport: httpx2.AsyncBaseTransport | None = None,
        connect_timeout_seconds: float = 5.0,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
        retry_backoff_seconds: float = 1.0,
        sleep: Sleep = asyncio.sleep,
        tracer: ModelTracer | None = None,
        external_aliases: frozenset[Alias] = DEFAULT_EXTERNAL_ALIASES,
        synthetic_data_only: bool = False,
    ) -> None:
        timeout = httpx2.Timeout(timeout_seconds, connect=connect_timeout_seconds)
        self._http = httpx2.AsyncClient(transport=transport, timeout=timeout)
        self._openai = AsyncOpenAI(
            base_url=base_url.rstrip("/") + "/v1",
            api_key=api_key.get_secret_value(),
            timeout=timeout,
            max_retries=0,
            http_client=self._http,
        )
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleep = sleep
        self._tracer = tracer or ModelTracer.disabled()
        self._external_aliases = external_aliases
        self._synthetic_data_only = synthetic_data_only

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        tracer: ModelTracer | None = None,
        record_as: RecordAs | None = None,
    ) -> Self:
        """A client configured from settings. Pass `tracer` to share one between clients;
        otherwise each builds its own from the settings. Without a `transport`, replay mode
        answers from the cassettes in `llm_cassettes` and `llm_agent_cassettes` (ADR-0027).

        `record_as` names the cassette an agents' client records to when the demo records
        (`llm_agent_cassettes` in record mode): `<record_as>.json`, one per process. A client
        without it replays `llm_cassettes` there, as intake does."""
        if settings.llm_base_url is None:
            raise LlmConfigMissingError(
                "RAINDEER_LLM_BASE_URL is not set (ADR-0012; see infra/compose/.env.example)"
            )
        if settings.llm_api_key is None:
            raise LlmConfigMissingError(
                "RAINDEER_LLM_API_KEY is not set (ADR-0012; see infra/compose/.env.example)"
            )
        if transport is None and settings.llm_replay_mode != "live":
            transport = _transport_from_settings(settings, record_as)
        return cls(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            transport=transport,
            connect_timeout_seconds=settings.llm_connect_timeout_seconds,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            retry_backoff_seconds=settings.llm_retry_backoff_seconds,
            tracer=tracer if tracer is not None else ModelTracer.from_settings(settings),
            external_aliases=settings.llm_external_aliases,
            synthetic_data_only=settings.synthetic_data_only,
        )

    @property
    def tracer(self) -> ModelTracer:
        """For a parent observation over several calls (`ModelTracer.run`, an agent run)."""
        return self._tracer

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def chat(
        self,
        alias: Alias,
        messages: Sequence[Message],
        ctx: CallContext,
        *,
        tools: Sequence[ToolSpec] = (),
        temperature: float | None = None,
    ) -> ChatResult:
        """One completion; returns the text, the tool calls, or both."""
        self._check_egress(alias, ctx, texts=_texts(messages), images=_images(messages))
        started = time.perf_counter()
        tool_params = [_tool_param(tool) for tool in tools]
        with self._tracer.observe(
            "llm.chat",
            "generation",
            alias,
            ctx,
            input=_traced_messages(messages),
            metadata=_image_count(messages) | ({"tools": [t.name for t in tools]} if tools else {}),
        ) as observation:
            completion, attempts = await self._send(
                alias,
                ctx,
                lambda: self._openai.chat.completions.create(
                    model=alias.value,
                    messages=[_message_param(m) for m in messages],
                    tools=tool_params or omit,
                    temperature=_or_omit(temperature),
                ),
                ChatCompletion,
            )
            message = _first_message(alias, completion, attempts=attempts)
            tool_calls = tuple(
                ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
                for call in message.tool_calls or ()
                if call.type == "function"
            )
            usage = _usage(completion.usage)
            observation.finish(
                attempts=attempts,
                model=completion.model,
                usage=usage,
                output={
                    "text": message.content,
                    "tool_calls": [{"name": c.name, "arguments": c.arguments} for c in tool_calls],
                },
            )
        return ChatResult(
            alias=alias,
            model=completion.model,
            usage=usage,
            latency_seconds=time.perf_counter() - started,
            attempts=attempts,
            text=message.content,
            tool_calls=tool_calls,
            finish_reason=completion.choices[0].finish_reason,
        )

    async def structured[T: BaseModel](
        self,
        alias: Alias,
        messages: Sequence[Message],
        output: type[T],
        ctx: CallContext,
        *,
        temperature: float | None = None,
    ) -> StructuredResult[T]:
        """An answer validated against `output`. An invalid answer is sent back once with its
        validation errors; a second invalid answer raises `StructuredOutputError`."""
        # The caller's messages only: the retry adds the model's answer and the correction text.
        self._check_egress(alias, ctx, texts=_texts(messages), images=_images(messages))
        started = time.perf_counter()
        response_format: ResponseFormatJSONSchema = {
            "type": "json_schema",
            "json_schema": {"name": output.__name__, "schema": output.model_json_schema()},
        }
        conversation = list(messages)
        attempts = 0
        usage: Usage | None = None
        error_types: tuple[str, ...] = ()
        # One generation per answer under one parent, so a retry shows up as the second.
        with self._tracer.observe(
            "llm.structured",
            "span",
            alias,
            ctx,
            input=_traced_messages(messages),
            metadata={"output_model": output.__name__} | _image_count(messages),
        ) as parent:
            for answer_number in (1, 2):
                with self._tracer.observe(
                    "llm.structured.answer",
                    "generation",
                    alias,
                    ctx,
                    parent=parent,
                    input=_traced_messages(conversation),
                    metadata=(
                        {"answer": answer_number, "correction_version": _CORRECTION_VERSION}
                        if answer_number > 1
                        else {"answer": answer_number}
                    ),
                ) as generation:
                    completion, sent = await self._send(
                        alias,
                        ctx,
                        partial(
                            self._openai.chat.completions.create,
                            model=alias.value,
                            messages=[_message_param(m) for m in conversation],
                            response_format=response_format,
                            temperature=_or_omit(temperature),
                        ),
                        ChatCompletion,
                    )
                    attempts += sent
                    answer_usage = _usage(completion.usage)
                    usage = _add_usage(usage, answer_usage)
                    content = _first_message(alias, completion, attempts=sent).content or ""
                    try:
                        parsed = output.model_validate_json(content)
                    except ValidationError as error:
                        errors = error.errors(
                            include_url=False, include_context=False, include_input=False
                        )
                        error_types = tuple(dict.fromkeys(e["type"] for e in errors))
                        correction = _CORRECTION.format(
                            errors=json.dumps(errors, ensure_ascii=False)
                        )
                        conversation += [Message("assistant", content), Message("user", correction)]
                        logger.warning(
                            "llm.invalid_output",
                            alias=alias.value,
                            prompt=ctx.prompt_name,
                            prompt_version=ctx.prompt_version,
                            correlation_id=ctx.correlation_id,
                            answer=answer_number,
                            error_types=list(error_types),
                        )
                        generation.finish(
                            attempts=sent,
                            outcome="invalid_output",
                            model=completion.model,
                            usage=answer_usage,
                            output=content,
                            metadata={"error_types": list(error_types)},
                        )
                        continue
                    generation.finish(
                        attempts=sent, model=completion.model, usage=answer_usage, output=content
                    )
                parent.finish(
                    attempts=attempts,
                    output=parsed.model_dump(mode="json"),
                    metadata={"answers": answer_number, "repaired": answer_number > 1},
                )
                return StructuredResult(
                    alias=alias,
                    model=completion.model,
                    usage=usage,
                    latency_seconds=time.perf_counter() - started,
                    attempts=attempts,
                    output=parsed,
                    repaired=answer_number > 1,
                )
            # The total is known here; `fail` then adds the error class.
            parent.finish(attempts=attempts, outcome="invalid_output", metadata={"answers": 2})
            raise StructuredOutputError(
                alias, output_model=output.__name__, answers=2, error_types=error_types
            )

    async def embed(self, alias: Alias, inputs: Sequence[str], ctx: CallContext) -> EmbedResult:
        """One vector per input, in input order."""
        self._check_egress(alias, ctx, texts=inputs)
        started = time.perf_counter()
        with self._tracer.observe(
            "llm.embed",
            "embedding",
            alias,
            ctx,
            input=list(inputs),
            metadata={"input_count": len(inputs)},
        ) as observation:
            response, attempts = await self._send(
                alias,
                ctx,
                lambda: self._openai.embeddings.create(
                    model=alias.value, input=list(inputs), encoding_format="float"
                ),
                CreateEmbeddingResponse,
            )
            by_index = {item.index: item.embedding for item in response.data}
            if len(response.data) != len(inputs) or sorted(by_index) != list(range(len(inputs))):
                raise ModelRequestError(
                    alias,
                    status_code=None,
                    reason="embedding count does not match the inputs",
                    attempts=attempts,
                )
            # Typed as always present, but the SDK doesn't check that the gateway sent it.
            usage = (
                Usage(prompt_tokens=response.usage.prompt_tokens, completion_tokens=None)
                if response.usage is not None
                else None
            )
            observation.finish(attempts=attempts, model=response.model, usage=usage)
        return EmbedResult(
            alias=alias,
            model=response.model,
            usage=usage,
            latency_seconds=time.perf_counter() - started,
            attempts=attempts,
            vectors=[by_index[i] for i in range(len(inputs))],
        )

    async def rerank(
        self,
        alias: Alias,
        query: str,
        documents: Sequence[str],
        ctx: CallContext,
        *,
        top_n: int | None = None,
    ) -> RerankResult:
        """Scores for `documents` against `query` through LiteLLM's rerank route, best first,
        each pointing back to its input index. Checked live in task 5.5: the gateway honours
        `top_n` and reports no model, so `model` is None."""
        self._check_egress(alias, ctx, texts=[query, *documents])
        started = time.perf_counter()
        body: dict[str, object] = {
            "model": alias.value,
            "query": query,
            "documents": list(documents),
        }
        if top_n is not None:
            body["top_n"] = top_n
        with self._tracer.observe(
            "llm.rerank",
            "span",
            alias,
            ctx,
            input={"query": query, "documents": list(documents)},
            metadata={"document_count": len(documents)},
        ) as observation:
            response, attempts = await self._send(
                alias,
                ctx,
                lambda: self._openai.post("/rerank", cast_to=httpx2.Response, body=body),
                httpx2.Response,
            )
            try:
                parsed: _RerankResponse | None = _RerankResponse.model_validate_json(
                    response.content
                )
            except ValidationError:
                parsed = None
            indices = [r.index for r in parsed.results] if parsed is not None else []
            if (
                parsed is None
                or any(not 0 <= index < len(documents) for index in indices)
                or len(set(indices)) != len(indices)
            ):
                raise ModelRequestError(
                    alias,
                    status_code=response.status_code,
                    reason="unexpected rerank response",
                    attempts=attempts,
                )
            ranked = sorted(parsed.results, key=lambda r: r.relevance_score, reverse=True)
            hits = tuple(RerankHit(index=r.index, score=r.relevance_score) for r in ranked)
            observation.finish(
                attempts=attempts,
                model=parsed.model,
                output=[{"index": hit.index, "score": hit.score} for hit in hits],
            )
        return RerankResult(
            alias=alias,
            model=parsed.model,
            usage=None,
            latency_seconds=time.perf_counter() - started,
            attempts=attempts,
            hits=hits,
        )

    async def ocr(
        self, alias: Alias, document: ImagePart | PdfDocument, ctx: CallContext
    ) -> OcrResult:
        """The text of a page image or PDF through LiteLLM's `/v1/ocr` route, as Markdown per
        page in page order. Phase 3's `OcrProvider` wraps this for a hosted OCR model."""
        if isinstance(document, ImagePart):
            self._check_egress(alias, ctx, images=1)
        else:
            self._check_egress(alias, ctx, documents=1)
        started = time.perf_counter()
        if isinstance(document, ImagePart):
            media_type: str = document.media_type
            url = _data_uri(media_type, document.data)
            document_param = {"type": "image_url", "image_url": url}
        else:
            media_type = "application/pdf"
            url = _data_uri(media_type, document.data)
            document_param = {"type": "document_url", "document_url": url}
        # Without it the answer may carry the page's embedded images as base64, which nothing
        # reads and every cassette would store.
        body: dict[str, object] = {
            "model": alias.value,
            "document": document_param,
            "include_image_base64": False,
        }
        described = {"media_type": media_type, "bytes": len(document.data)}
        with self._tracer.observe(
            "llm.ocr",
            "generation",
            alias,
            ctx,
            input={"document": described},
            metadata={"media_type": media_type, "document_bytes": len(document.data)},
        ) as observation:
            response, attempts = await self._send(
                alias,
                ctx,
                lambda: self._openai.post("/ocr", cast_to=httpx2.Response, body=body),
                httpx2.Response,
            )
            try:
                parsed: _OcrResponse | None = _OcrResponse.model_validate_json(response.content)
            except ValidationError:
                parsed = None
            indices = [page.index for page in parsed.pages] if parsed is not None else []
            # A blank page still comes back as a page with empty text, so no pages is malformed.
            if parsed is None or not indices or len(set(indices)) != len(indices):
                raise ModelRequestError(
                    alias,
                    status_code=response.status_code,
                    reason="unexpected OCR response",
                    attempts=attempts,
                )
            pages = tuple(
                OcrPage(index=page.index, markdown=page.markdown)
                for page in sorted(parsed.pages, key=lambda page: page.index)
            )
            pages_processed = parsed.usage_info.pages_processed if parsed.usage_info else None
            observation.finish(
                attempts=attempts,
                model=parsed.model,
                output=[page.markdown for page in pages],
                metadata={"page_count": len(pages)}
                | ({"pages_processed": pages_processed} if pages_processed is not None else {}),
            )
        return OcrResult(
            alias=alias,
            model=parsed.model,
            usage=None,
            latency_seconds=time.perf_counter() - started,
            attempts=attempts,
            pages=pages,
            pages_processed=pages_processed,
        )

    def requires_redaction(self, alias: Alias) -> bool:
        """Whether text to `alias` must be redacted or public: an external alias that isn't
        approved (ADR-0017). Callers redact their messages for it; the guard checks."""
        return alias in self._external_aliases and alias not in APPROVED_EXTERNAL_ALIASES

    def _check_egress(
        self,
        alias: Alias,
        ctx: CallContext,
        *,
        texts: Iterable[str] = (),
        images: int = 0,
        documents: int = 0,
    ) -> None:
        """Refuse content that may not leave the local environment (ADR-0017): for an external
        alias that isn't approved, text must be `RedactedText`, `PublicText` (ADR-0022) or
        `OutboundText` joined from them (ADR-0023), and images and documents need synthetic
        mode. Empty text carries nothing and passes. Runs before tracing, so a refused call
        leaves no trace."""
        if not self.requires_redaction(alias):
            return
        reason: str | None = None
        if any(
            text and not isinstance(text, RedactedText | PublicText | OutboundText)
            for text in texts
        ):
            reason = "unredacted_text"
        elif images and not self._synthetic_data_only:
            reason = "image"
        elif documents and not self._synthetic_data_only:
            reason = "document"
        if reason is not None:
            logger.warning(
                "llm.egress_refused",
                alias=alias.value,
                reason=reason,
                prompt=ctx.prompt_name,
                prompt_version=ctx.prompt_version,
                correlation_id=ctx.correlation_id,
            )
            raise EgressRefusedError(alias, reason=reason)

    async def _send[R](
        self,
        alias: Alias,
        ctx: CallContext,
        call: Callable[[], Awaitable[object]],
        expected: type[R],
    ) -> tuple[R, int]:
        """Run `call`, retrying an unavailable model with doubling backoff. Returns the result
        and the number of requests sent.

        The SDK doesn't validate a 200 answer: a non-JSON body comes back as a string, and an
        invalid JSON body raises a `ValueError` that quotes it. Both become `ModelRequestError`.
        """
        log = logger.bind(
            alias=alias.value,
            prompt=ctx.prompt_name,
            prompt_version=ctx.prompt_version,
            correlation_id=ctx.correlation_id,
        )
        attempt = 0
        while True:
            attempt += 1
            failure: tuple[int | None, str] | None = None
            budget = False
            result: object = None
            try:
                result = await call()
            except APIStatusError as error:
                # LiteLLM's error type once its `max_budget` is spent, sent with a 429 (captured
                # in task 7.4). Not temporary, whatever the status (some budget errors come as
                # 400): rejected at once, so it isn't taken for an outage (ADR-0022, Errors).
                budget = error.type == BUDGET_EXCEEDED
                failure = (
                    error.status_code,
                    BUDGET_EXCEEDED if budget else f"status {error.status_code}",
                )
            except APIConnectionError as error:  # includes APITimeoutError
                failure = (None, type(error).__name__)
            except ValueError:
                pass  # `result` stays None and fails the type check below
            if failure is None:
                if isinstance(result, expected):
                    return result, attempt
                log.warning("llm.request_failed", attempt=attempt, reason="unexpected response")
                raise ModelRequestError(
                    alias, status_code=None, reason="unexpected response", attempts=attempt
                )
            status, reason = failure
            log = log.bind(attempt=attempt, reason=reason)
            rejected = status is not None and status < 500 and status not in _TRANSIENT_4XX
            if rejected or budget:
                log.warning("llm.request_failed")
                raise ModelRequestError(alias, status_code=status, reason=reason, attempts=attempt)
            if attempt > self._max_retries:
                log.warning("llm.unavailable")
                raise ModelUnavailableError(alias, attempts=attempt, reason=reason)
            delay = self._retry_backoff_seconds * 2 ** (attempt - 1)
            log.warning("llm.retry", delay_seconds=delay)
            await self._sleep(delay)


def _transport_from_settings(
    settings: Settings, record_as: RecordAs | None
) -> httpx2.AsyncBaseTransport:
    """Replay or record mode's transport, so the client never calls the gateway live while the
    mode says it doesn't (ADR-0027)."""
    if settings.llm_replay_mode == "replay":
        directories = [
            directory
            for directory in (settings.llm_cassettes, settings.llm_agent_cassettes)
            if directory is not None
        ]
        if not directories:
            raise LlmConfigMissingError(
                "RAINDEER_LLM_REPLAY_MODE=replay needs RAINDEER_LLM_CASSETTES (ADR-0027)"
            )
        return CassetteDirectoryTransport(*directories)
    if settings.llm_agent_cassettes is None:
        raise LlmConfigMissingError(
            "RAINDEER_LLM_REPLAY_MODE=record records only through a transport passed in (the "
            "evals, the smoke suite) or on the demo stack (RAINDEER_LLM_AGENT_CASSETTES)"
        )
    if record_as is None:
        # Intake on the demo stack replays; only the agents call the gateway.
        if settings.llm_cassettes is None:
            raise LlmConfigMissingError(
                "recording the agents needs RAINDEER_LLM_CASSETTES for intake (ADR-0027)"
            )
        return CassetteDirectoryTransport(settings.llm_cassettes)
    return ReplayTransport("record", settings.llm_agent_cassettes / f"{record_as}.json")


def _or_omit(temperature: float | None) -> float | Omit:
    # Left out when unset, so requests recorded before temperatures existed still match.
    return omit if temperature is None else temperature


def _texts(messages: Sequence[Message]) -> list[str]:
    # A tool call's arguments go back to the model in a tool loop, so they are text it is sent.
    return [
        text
        for message in messages
        for text in (message.content, *(call.arguments for call in message.tool_calls))
    ]


def _images(messages: Sequence[Message]) -> int:
    return sum(len(message.images) for message in messages)


def _message_param(message: Message) -> ChatCompletionMessageParam:
    match message.role:
        case "system":
            return {"role": "system", "content": message.content}
        case "user" if message.images:
            parts: list[ChatCompletionContentPartParam] = [
                {"type": "text", "text": message.content},
                *(_image_param(image) for image in message.images),
            ]
            return {"role": "user", "content": parts}
        case "user":
            return {"role": "user", "content": message.content}
        case "assistant" if message.tool_calls:
            # No text next to the calls is sent as null, as the model returned it.
            return {
                "role": "assistant",
                "content": message.content or None,
                "tool_calls": [_tool_call_param(call) for call in message.tool_calls],
            }
        case "assistant":
            return {"role": "assistant", "content": message.content}
        case "tool":
            # Checked by `Message`; repeated here for the type checker.
            assert message.tool_call_id is not None
            return {
                "role": "tool",
                "tool_call_id": message.tool_call_id,
                "content": message.content,
            }


def _tool_call_param(call: ToolCall) -> ChatCompletionMessageFunctionToolCallParam:
    return {
        "type": "function",
        "id": call.id,
        "function": {"name": call.name, "arguments": call.arguments},
    }


def _image_param(image: ImagePart) -> ChatCompletionContentPartImageParam:
    return {"type": "image_url", "image_url": {"url": _data_uri(image.media_type, image.data)}}


def _data_uri(media_type: str, data: bytes) -> str:
    return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"


def _tool_param(tool: ToolSpec) -> ChatCompletionFunctionToolParam:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters.model_json_schema(),
        },
    }


def _first_message(
    alias: Alias, completion: ChatCompletion, *, attempts: int
) -> ChatCompletionMessage:
    # The SDK builds the response without validating it, so `message` can be missing.
    message = completion.choices[0].message if completion.choices else None
    if message is None:
        raise ModelRequestError(
            alias, status_code=None, reason="no message in the response", attempts=attempts
        )
    return message


def _traced_messages(messages: Sequence[Message]) -> list[dict[str, object]]:
    # Only recorded with content tracing on (ModelTracer). Images by type and size, never their
    # bytes: content tracing covers text only (ADR-0013 amendment 2026-10-04).
    traced: list[dict[str, object]] = []
    for message in messages:
        entry: dict[str, object] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            entry["tool_calls"] = [
                {"name": call.name, "arguments": call.arguments} for call in message.tool_calls
            ]
        if message.tool_call_id is not None:
            entry["tool_call_id"] = message.tool_call_id
        if message.images:
            entry["images"] = [
                {"media_type": image.media_type, "bytes": len(image.data)}
                for image in message.images
            ]
        traced.append(entry)
    return traced


def _image_count(messages: Sequence[Message]) -> dict[str, object]:
    count = sum(len(message.images) for message in messages)
    return {"image_count": count} if count else {}


def _usage(usage: CompletionUsage | None) -> Usage | None:
    if usage is None:
        return None
    return Usage(prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)


def _add_usage(total: Usage | None, more: Usage | None) -> Usage | None:
    if total is None or more is None:
        return more or total

    def add(a: int | None, b: int | None) -> int | None:
        return None if a is None or b is None else a + b

    return Usage(
        prompt_tokens=add(total.prompt_tokens, more.prompt_tokens),
        completion_tokens=add(total.completion_tokens, more.completion_tokens),
    )
