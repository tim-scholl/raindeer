"""Adapts a structured-output request bound for Anthropic (task 9.2, ADR-0022 amendment
2026-11-18).

- Anthropic refuses `discriminator` beside `anyOf` or `oneOf` ("For 'anyOf', 'discriminator' is not
  supported"), and Pydantic writes it for every discriminated union in the app's answer models.
  The union's branches still carry their own `type` or `kind` constant, so the model sees the same
  choice, and the app validates the answer against the full model as before.
- After a tool loop the history holds tool calls, LiteLLM adds a dummy tool, and Anthropic refuses
  the What if answer's schema beside it ("The compiled grammar is too large"). The answer calls no
  tool, so `tool_choice` none is sent.
Pure: no LiteLLM import, so the backend's tests load it from this file.
"""

from typing import Any

ANTHROPIC = "anthropic/"
UNIONS = ("anyOf", "oneOf")


def without_discriminators(schema: Any) -> Any:
    """A copy of `schema` without the `discriminator` keyword of any union in it. Every value but
    a `properties` map is walked as a schema, which suits Pydantic's output; a data value such as
    a `default` holding both `anyOf` and `discriminator` would lose the key too."""
    if isinstance(schema, list):
        return [without_discriminators(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    union = any(key in schema for key in UNIONS)
    return {
        key: _walk(key, value)
        for key, value in schema.items()
        if not (union and key == "discriminator")
    }


def _walk(key: str, value: Any) -> Any:
    if key == "properties" and isinstance(value, dict):
        # Property names are field names, never keywords: only their schemas are walked.
        return {name: without_discriminators(field) for name, field in value.items()}
    return without_discriminators(value)


def adapt_for_anthropic(kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """The structured request as Anthropic takes it, or None when it goes elsewhere or needs
    nothing changed."""
    if not str(kwargs.get("model", "")).startswith(ANTHROPIC):
        return None
    response_format = kwargs.get("response_format")
    if not isinstance(response_format, dict):
        return None
    json_schema = response_format.get("json_schema")
    if not isinstance(json_schema, dict) or "schema" not in json_schema:
        return None
    adapted = dict(kwargs)
    schema = json_schema["schema"]
    stripped = without_discriminators(schema)
    if stripped != schema:
        adapted["response_format"] = {
            **response_format,
            "json_schema": {**json_schema, "schema": stripped},
        }
    if _answers_after_tool_calls(kwargs):
        # LiteLLM adds a dummy tool for the history's tool blocks, and Anthropic then compiles
        # the What if answer's schema into too large a grammar. No tool may be called here anyway.
        adapted["tool_choice"] = "none"
    return adapted if adapted != kwargs else None


def _answers_after_tool_calls(kwargs: dict[str, Any]) -> bool:
    """A structured answer with no tools of its own after a history holding tool calls."""
    if kwargs.get("tools") or kwargs.get("tool_choice"):
        return False
    messages = kwargs.get("messages") or []
    return any(
        isinstance(m, dict) and (m.get("tool_calls") or m.get("role") == "tool") for m in messages
    )
