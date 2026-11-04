"""Model call errors (ADR-0013).

Messages and reprs hold the alias, status codes and error types only, never prompt or response
text. They are raised without the SDK's exception attached, whose message quotes the response
body.
"""

from raindeer.llm.aliases import Alias

# `ModelRequestError.reason` when the gateway's `max_budget` is spent (task 7.4). Callers that
# would blame a document or a case for a rejection check it: the gateway's state isn't theirs.
BUDGET_EXCEEDED = "budget_exceeded"


class LlmError(Exception):
    """Base of all model call errors."""

    def __init__(self, alias: Alias, message: str) -> None:
        super().__init__(f"{alias.value}: {message}")
        self.alias = alias


class LlmConfigMissingError(RuntimeError):
    """RAINDEER_LLM_BASE_URL or RAINDEER_LLM_API_KEY is not set."""


class EgressRefusedError(LlmError):
    """Content that may not leave the local environment was about to go to an external alias
    that isn't approved (ADR-0017). Raised before anything is sent; `reason` is a fixed code:
    `unredacted_text`, `image` or `document`."""

    def __init__(self, alias: Alias, *, reason: str) -> None:
        super().__init__(alias, f"egress refused for an external alias ({reason}), ADR-0017")
        self.reason = reason


class ModelUnavailableError(LlmError):
    """Connection error, timeout, 408, 429 or 5xx, still failing after the configured retries.
    A spent gateway budget is not one: it is a `ModelRequestError` (task 7.4)."""

    def __init__(self, alias: Alias, *, attempts: int, reason: str) -> None:
        super().__init__(alias, f"model unavailable after {attempts} attempt(s): {reason}")
        self.attempts = attempts
        self.reason = reason


class ModelRequestError(LlmError):
    """The gateway rejected the request (other 4xx, or its budget is spent: `reason`
    `budget_exceeded`), or answered in an unexpected shape."""

    def __init__(
        self, alias: Alias, *, status_code: int | None, reason: str, attempts: int
    ) -> None:
        super().__init__(alias, f"request failed ({reason})")
        self.status_code = status_code
        self.reason = reason
        # Requests sent, including retries of an unavailable model before the rejection.
        self.attempts = attempts


class StructuredOutputError(LlmError):
    """The answer failed the output model's validation twice."""

    def __init__(
        self, alias: Alias, *, output_model: str, answers: int, error_types: tuple[str, ...]
    ) -> None:
        # Pydantic error types are fixed codes (`missing`, `json_invalid`), never input values.
        super().__init__(
            alias,
            f"no valid {output_model} after {answers} answers; last errors: "
            + ", ".join(error_types),
        )
        self.output_model = output_model
        self.answers = answers
        self.error_types = error_types
