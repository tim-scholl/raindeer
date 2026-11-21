"""The gateway's schema hook (task 9.2, ADR-0022 amendment 2026-11-18). Anthropic refuses a
structured-output schema with `discriminator` beside `anyOf` or `oneOf`, which Pydantic writes
for every discriminated union, and it refuses the What if answer's schema as too large a grammar
next to the dummy tool LiteLLM adds when the history holds tool calls. The hook in
infra/litellm/hooks drops the keyword and, for such a request, sets `tool_choice` to none; the
app's request and the answer's validation are unchanged. The module is loaded from its file: it
lives in the gateway image, not in the app."""

import copy
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from raindeer.agents.chat import ModelChatAnswer
from raindeer.agents.drafter import answer_model
from raindeer.agents.explainer import ModelExplanation
from raindeer.agents.verifier import Judgement
from raindeer.agents.what_if import ModelWhatIfAnswer
from raindeer.domain.drafts import DraftType

REPO = Path(__file__).resolve().parents[3]
HOOKS = REPO / "infra" / "litellm" / "hooks"
COMPOSE = REPO / "infra" / "compose" / "docker-compose.yml"
SHOWCASE = REPO / "infra" / "litellm" / "config.showcase.yaml"


def _schema_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("raindeer_schema", HOOKS / "raindeer_schema.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


schema_hook = _schema_module()


TOOL_HISTORY: list[dict[str, Any]] = [
    {"role": "user", "content": "TEST question"},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "t", "arguments": "{}"}}
        ],
    },
    {"role": "tool", "tool_call_id": "call_1", "content": "TEST result"},
    {"role": "user", "content": "TEST instruction"},
]


def _kwargs(
    model: str, schema: dict[str, Any], messages: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {
        "model": model,
        "messages": messages or [{"role": "user", "content": "TEST"}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "Answer", "schema": schema},
        },
    }


def _keywords(schema: object) -> int:
    return json.dumps(schema).count('"discriminator"')


def _by_hand(schema: Any) -> Any:
    """The schema with every `discriminator` keyword deleted, written apart from the hook's walk:
    Pydantic writes the keyword only beside a union and names no field `discriminator` here."""
    copied = copy.deepcopy(schema)
    stack = [copied]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            node.pop("discriminator", None)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return copied


@pytest.mark.parametrize(
    "output",
    [ModelExplanation, ModelChatAnswer, ModelWhatIfAnswer, answer_model(DraftType.APPEAL)],
)
def test_an_anthropic_request_loses_every_discriminator_and_nothing_else(output: Any) -> None:
    schema = output.model_json_schema()
    assert _keywords(schema) > 0
    kwargs = _kwargs("anthropic/claude-sonnet-5-5", schema)
    before = copy.deepcopy(kwargs)

    changed = schema_hook.adapt_for_anthropic(kwargs)

    assert changed is not None
    sent = changed["response_format"]["json_schema"]["schema"]
    assert _keywords(sent) == 0
    # Only the keyword goes: the same schema once it's deleted from the original by hand.
    assert sent == _by_hand(schema)
    assert changed["messages"] == kwargs["messages"]
    # The caller's request is left as it was.
    assert kwargs == before


def test_another_provider_or_a_schema_without_one_is_left_alone() -> None:
    explanation = ModelExplanation.model_json_schema()
    assert schema_hook.adapt_for_anthropic(_kwargs("cerebras/qwen-3.8-27b", explanation)) is None
    judgement = Judgement.model_json_schema()
    assert _keywords(judgement) == 0
    assert schema_hook.adapt_for_anthropic(_kwargs("anthropic/claude-haiku-5-5", judgement)) is None
    plain = {"model": "anthropic/claude-sonnet-5-5", "messages": []}
    assert schema_hook.adapt_for_anthropic(plain) is None


def test_a_property_named_discriminator_is_kept() -> None:
    schema = {
        "type": "object",
        "properties": {"discriminator": {"type": "string"}},
        "required": ["discriminator"],
    }
    assert schema_hook.without_discriminators(schema) == schema


def test_the_showcase_mapping_registers_the_hook_and_compose_mounts_it() -> None:
    settings = yaml.safe_load(SHOWCASE.read_text())["litellm_settings"]
    assert "raindeer_hooks.anthropic_schema_hook" in settings["callbacks"]
    litellm = yaml.safe_load(COMPOSE.read_text())["services"]["litellm"]
    assert litellm["environment"]["PYTHONPATH"] == "/raindeer/hooks"
    assert "../litellm/hooks:/raindeer/hooks:ro" in litellm["volumes"]
    assert (HOOKS / "raindeer_hooks.py").is_file()


def test_a_structured_answer_after_tool_calls_may_call_no_tool() -> None:
    schema = ModelWhatIfAnswer.model_json_schema()
    kwargs = _kwargs("anthropic/claude-sonnet-5-5", schema, TOOL_HISTORY)

    changed = schema_hook.adapt_for_anthropic(kwargs)

    assert changed is not None
    assert changed["tool_choice"] == "none"
    assert "tool_choice" not in kwargs
    # Without tool calls in the history there's no dummy tool, so nothing to say.
    alone = schema_hook.adapt_for_anthropic(_kwargs("anthropic/claude-sonnet-5-5", schema))
    assert alone is not None and "tool_choice" not in alone


def test_a_request_with_its_own_tools_or_choice_keeps_them() -> None:
    judgement = Judgement.model_json_schema()
    tools = [{"type": "function", "function": {"name": "t", "parameters": {"type": "object"}}}]
    with_tools = {**_kwargs("anthropic/claude-sonnet-5-5", judgement, TOOL_HISTORY), "tools": tools}
    assert schema_hook.adapt_for_anthropic(with_tools) is None
    chosen = {
        **_kwargs("anthropic/claude-haiku-5-5", judgement, TOOL_HISTORY),
        "tool_choice": "auto",
    }
    assert schema_hook.adapt_for_anthropic(chosen) is None
    # A tool loop's own call: no schema, so it's left alone.
    loop = {"model": "anthropic/claude-sonnet-5-5", "messages": TOOL_HISTORY, "tools": tools}
    assert schema_hook.adapt_for_anthropic(loop) is None
