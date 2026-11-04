"""Model call tracing to Langfuse (ADR-0014).

One observation per client call, holding the alias, the prompt name and version, the model the
gateway reports, usage, the number of requests sent and the outcome. Prompt and response text
goes in only with content tracing on (`RAINDEER_LLM_TRACE_CONTENT`), which settings allow only
with a local Langfuse. Without keys no Langfuse client is created at all.

An agent run opens one parent observation with `run`; every call made inside it nests under that
parent, so a run's steps and tool calls show up as one tree (ADR-0023).

The SDK gets a tracer provider of its own and exports only its own spans, so the global
OpenTelemetry provider and any other instrumentation stay untouched.
"""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal, Self

from langfuse import Langfuse, LangfuseEmbedding, LangfuseGeneration, LangfuseSpan
from langfuse.span_filter import is_langfuse_span
from langfuse.types import SpanLevel
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelRequestError, ModelUnavailableError, StructuredOutputError
from raindeer.llm.types import CallContext, Usage

type ObservationKind = Literal["span", "generation", "embedding"]
type Outcome = Literal["ok", "invalid_output", "unavailable", "request_error", "error"]
type _LangfuseObservation = LangfuseSpan | LangfuseGeneration | LangfuseEmbedding

# The run the current task is in, with the tracer that opened it: another tracer's observation
# belongs to another Langfuse client and can't be a parent.
_current_run: ContextVar[tuple["ModelTracer", "Observation"] | None] = ContextVar(
    "raindeer_llm_current_run", default=None
)


class Observation:
    """One traced call or structured-output answer. Does nothing when tracing is off."""

    def __init__(self, observation: _LangfuseObservation | None, *, content: bool) -> None:
        self._observation = observation
        self._content = content
        self._has_children = False
        self._ended = False

    def finish(
        self,
        *,
        attempts: int,
        outcome: Outcome = "ok",
        model: str | None = None,
        usage: Usage | None = None,
        output: object = None,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Record the result; `output` is kept only with content tracing on."""
        if self._observation is None:
            return
        level: SpanLevel = "DEFAULT" if outcome == "ok" else "WARNING"
        recorded: dict[str, object] = {"outcome": outcome, **_attempts(attempts)}
        # Langfuse keeps `model` only on generations and embeddings; spans (rerank) need it here.
        if model is not None:
            recorded["reported_model"] = model
        self._observation.update(
            metadata={**recorded, **(metadata or {})},
            level=level,
            model=model,
            usage_details=_usage_details(usage),
            output=output if self._content else None,
        )

    def fail(self, error: BaseException) -> None:
        """Record a failure by its error class and fixed reason, never its message."""
        if self._observation is None:
            return
        outcome, status = _failure(error)
        attempts = getattr(error, "attempts", None)
        recorded: dict[str, object] = {"outcome": outcome, "error_class": type(error).__name__}
        # A parent's attempts are its children's; the error only knows the last child's.
        if isinstance(attempts, int) and not self._has_children:
            recorded.update(_attempts(attempts))
        if isinstance(error, StructuredOutputError):
            recorded["error_types"] = list(error.error_types)
        self._observation.update(metadata=recorded, level="ERROR", status_message=status)

    def _end(self) -> None:
        if self._observation is not None and not self._ended:
            self._ended = True
            self._observation.end()


class ModelTracer:
    """Creates the observations of `LlmClient` calls."""

    def __init__(
        self,
        langfuse: Langfuse | None = None,
        *,
        provider: TracerProvider | None = None,
        content: bool = False,
    ) -> None:
        self._langfuse = langfuse
        self._provider = provider
        self._content = content

    @classmethod
    def disabled(cls) -> Self:
        return cls()

    @classmethod
    def create(
        cls,
        *,
        host: str,
        public_key: SecretStr,
        secret_key: SecretStr,
        content: bool,
        span_exporter: SpanExporter | None = None,
    ) -> Self:
        """A tracer sending to `host`; tests pass an in-memory `span_exporter` instead."""
        provider = TracerProvider()
        langfuse = Langfuse(
            public_key=public_key.get_secret_value(),
            secret_key=secret_key.get_secret_value(),
            # Passed explicitly: the SDK would otherwise read LANGFUSE_BASE_URL first and fall
            # back to Langfuse Cloud.
            base_url=host,
            tracer_provider=provider,
            should_export_span=is_langfuse_span,
            span_exporter=span_exporter,
        )
        # LANGFUSE_DEBUG makes the SDK log every span in full, text included (AGENTS rule 6);
        # WARNING is its default and the floor in raindeer.log.
        sdk_logger = logging.getLogger("langfuse")
        if sdk_logger.level < logging.WARNING:
            sdk_logger.setLevel(logging.WARNING)
        return cls(langfuse, provider=provider, content=content)

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Off without keys; settings guarantee a host when the keys are set."""
        public_key, secret_key = settings.langfuse_public_key, settings.langfuse_secret_key
        if public_key is None or secret_key is None or settings.langfuse_host is None:
            return cls.disabled()
        return cls.create(
            host=settings.langfuse_host,
            public_key=public_key,
            secret_key=secret_key,
            content=settings.llm_trace_content,
        )

    @property
    def enabled(self) -> bool:
        return self._langfuse is not None

    @contextmanager
    def observe(
        self,
        name: str,
        kind: ObservationKind,
        alias: Alias,
        ctx: CallContext,
        *,
        parent: Observation | None = None,
        input: object = None,
        metadata: Mapping[str, object] | None = None,
    ) -> Iterator[Observation]:
        """An observation for the block; an exception escaping it is recorded, then re-raised.
        Without `parent`, the observation nests under the current `run`, if any."""
        current = _current_run.get()
        if parent is None and current is not None and current[0] is self:
            parent = current[1]
        observation = Observation(
            self._start(name, kind, alias, ctx, parent, input, metadata), content=self._content
        )
        try:
            yield observation
        except BaseException as error:
            observation.fail(error)
            raise
        finally:
            observation._end()

    @contextmanager
    def run(
        self,
        name: str,
        alias: Alias,
        ctx: CallContext,
        *,
        metadata: Mapping[str, object] | None = None,
    ) -> Iterator[Observation]:
        """A parent span for every call made in the block, in this task and the tasks and
        threads it starts (an agent run, ADR-0023)."""
        with self.observe(name, "span", alias, ctx, metadata=metadata) as observation:
            token = _current_run.set((self, observation))
            try:
                yield observation
            finally:
                _current_run.reset(token)

    def flush(self) -> None:
        if self._langfuse is not None:
            self._langfuse.flush()

    def shutdown(self) -> None:
        if self._langfuse is not None:
            self._langfuse.shutdown()

    def _start(
        self,
        name: str,
        kind: ObservationKind,
        alias: Alias,
        ctx: CallContext,
        parent: Observation | None,
        input: object,
        metadata: Mapping[str, object] | None,
    ) -> _LangfuseObservation | None:
        if self._langfuse is None:
            return None
        fields: dict[str, object] = {
            "alias": alias.value,
            "prompt_name": ctx.prompt_name,
            "prompt_version": ctx.prompt_version,
            **(metadata or {}),
        }
        if ctx.correlation_id is not None:
            fields["correlation_id"] = ctx.correlation_id
        recorded_input = input if self._content else None
        if parent is not None and parent._observation is not None:
            parent._has_children = True
            starter: Langfuse | _LangfuseObservation = parent._observation
        else:
            starter = self._langfuse
        # One call per kind: the SDK's overloads type the result by the literal `as_type`.
        match kind:
            case "span":
                return starter.start_observation(
                    name=name,
                    as_type="span",
                    input=recorded_input,
                    metadata=fields,
                    version=ctx.prompt_version,
                )
            case "generation":
                return starter.start_observation(
                    name=name,
                    as_type="generation",
                    input=recorded_input,
                    metadata=fields,
                    version=ctx.prompt_version,
                )
            case "embedding":
                return starter.start_observation(
                    name=name,
                    as_type="embedding",
                    input=recorded_input,
                    metadata=fields,
                    version=ctx.prompt_version,
                )


def _attempts(attempts: int) -> dict[str, object]:
    return {"attempts": attempts, "retries": attempts - 1}


def _usage_details(usage: Usage | None) -> dict[str, int] | None:
    if usage is None:
        return None
    details = {"input": usage.prompt_tokens, "output": usage.completion_tokens}
    return {key: value for key, value in details.items() if value is not None} or None


def _failure(error: BaseException) -> tuple[Outcome, str]:
    """The outcome and a status message from fixed strings only: an error's message can quote
    a response body (the SDK's) or anything else (an unexpected exception)."""
    name = type(error).__name__
    match error:
        case ModelUnavailableError():
            return "unavailable", f"{name}: {error.reason}"
        case ModelRequestError():
            return "request_error", f"{name}: {error.reason}"
        case StructuredOutputError():
            return "invalid_output", f"{name}: {', '.join(error.error_types)}"
        case _:
            return "error", name
