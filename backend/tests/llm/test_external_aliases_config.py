"""The LiteLLM mapping against the external-alias setting (ADR-0017, task 3.5; ADR-0021, task 5.5).

Every alias whose provider isn't local must be in the default of RAINDEER_LLM_EXTERNAL_ALIASES
(the `Settings` default and `.env.example`), and every approved alias must still map to the
provider the owner approved. Provider names live here, not in backend/src (ADR-0004).
"""

from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

from raindeer.config import Settings
from raindeer.llm.aliases import APPROVED_EXTERNAL_ALIASES, Alias

REPO = Path(__file__).resolve().parents[3]
LITELLM_CONFIGS = sorted((REPO / "infra" / "litellm").glob("config.*.yaml"))
ENV_EXAMPLE = REPO / "infra" / "compose" / ".env.example"

# Model servers the developer runs on their own network (ADR-0017). A prefix counts as local only
# with its api_base from the local variable for that server, so a hosted endpoint under the same
# prefix isn't local (ADR-0021 and its amendment, task 5.5).
LOCAL_ROUTES = {
    "ollama/": "os.environ/OLLAMA_API_BASE",
    "ollama_chat/": "os.environ/OLLAMA_API_BASE",
    "hosted_vllm/": "os.environ/RERANK_API_BASE",
}
# The provider each approved alias was approved for. raindeer-ocr: Mistral OCR under zero data
# retention (owner, 2026-10-07).
APPROVED_PROVIDERS = {Alias.OCR: "mistral/"}


class Route(NamedTuple):
    # The LiteLLM model string, e.g. `ollama_chat/<tag>`, and its api_base as written in the config.
    model: str
    api_base: str | None = None


def _models(config: Path) -> dict[str, Route]:
    """Alias name to where LiteLLM sends it."""
    loaded = yaml.safe_load(config.read_text())
    return {
        entry["model_name"]: Route(
            entry["litellm_params"]["model"], entry["litellm_params"].get("api_base")
        )
        for entry in loaded["model_list"]
    }


def _is_local(route: Route) -> bool:
    # A model without a provider prefix goes to LiteLLM's default provider: not local.
    return any(
        route.model.startswith(prefix) and route.api_base == api_base
        for prefix, api_base in LOCAL_ROUTES.items()
    )


def _destination(route: Route) -> str:
    provider = route.model.split("/")[0]
    return provider if route.api_base is None else f"{provider} at {route.api_base}"


def egress_problems(models: dict[str, Route], external: frozenset[Alias]) -> list[str]:
    """What's wrong with `external` as the default for this mapping; empty when nothing is."""
    problems = [
        f"{name} maps to {_destination(route)}, which isn't local, but isn't listed as external"
        for name, route in models.items()
        if not _is_local(route) and name not in {alias.value for alias in external}
    ]
    problems += [
        f"{alias.value} is approved for {provider} but maps to {models[alias.value].model}"
        for alias, provider in APPROVED_PROVIDERS.items()
        if alias.value in models and not models[alias.value].model.startswith(provider)
    ]
    return problems


def _env_example_external() -> frozenset[Alias]:
    lines = ENV_EXAMPLE.read_text().splitlines()
    (value,) = [
        line.split("=", 1)[1] for line in lines if line.startswith("RAINDEER_LLM_EXTERNAL_ALIASES=")
    ]
    return frozenset(Alias(part.strip()) for part in value.split(",") if part.strip())


def _settings_default() -> frozenset[Alias]:
    default = Settings.model_fields["llm_external_aliases"].default
    assert isinstance(default, frozenset)
    return default


# --- the real files --------------------------------------------------------------------------


def test_there_is_a_litellm_config_to_check() -> None:
    assert LITELLM_CONFIGS
    for config in LITELLM_CONFIGS:
        assert Alias.OCR.value in _models(config), config.name


def test_every_external_alias_is_in_the_settings_default() -> None:
    for config in LITELLM_CONFIGS:
        assert egress_problems(_models(config), _settings_default()) == [], config.name


def test_every_external_alias_is_in_the_env_example_default() -> None:
    for config in LITELLM_CONFIGS:
        assert egress_problems(_models(config), _env_example_external()) == [], config.name


def test_settings_and_env_example_have_the_same_default() -> None:
    assert _env_example_external() == _settings_default()


def test_every_approved_alias_names_its_approved_provider_here() -> None:
    assert set(APPROVED_PROVIDERS) == APPROVED_EXTERNAL_ALIASES


# --- the check fails where it should ---------------------------------------------------------


def _dev_models() -> dict[str, Route]:
    return _models(REPO / "infra" / "litellm" / "config.dev.yaml")


def test_check_fails_when_an_external_alias_is_removed_from_the_default() -> None:
    problems = egress_problems(_dev_models(), _settings_default() - {Alias.OCR})
    assert problems == [
        "raindeer-ocr maps to mistral, which isn't local, but isn't listed as external"
    ]


def test_check_fails_when_a_text_alias_moves_to_a_hosted_provider_unlisted() -> None:
    models = _dev_models() | {Alias.EXPLAIN.value: Route("mistral/some-chat-model")}
    assert egress_problems(models, _settings_default()) == [
        "raindeer-explain maps to mistral, which isn't local, but isn't listed as external"
    ]
    assert egress_problems(models, _settings_default() | {Alias.EXPLAIN}) == []


def test_check_fails_when_the_approved_ocr_alias_is_remapped() -> None:
    models = _dev_models() | {Alias.OCR.value: Route("azure_ai/some-ocr-model")}
    assert egress_problems(models, _settings_default()) == [
        "raindeer-ocr is approved for mistral/ but maps to azure_ai/some-ocr-model"
    ]


def test_a_model_without_a_provider_prefix_is_not_local() -> None:
    models = _dev_models() | {Alias.SMALL.value: Route("some-model")}
    assert len(egress_problems(models, _settings_default())) == 1


def test_the_reranker_maps_to_the_local_rerank_server() -> None:
    route = _dev_models()[Alias.RERANK.value]
    assert route.model.startswith("hosted_vllm/")
    assert route.api_base == "os.environ/RERANK_API_BASE"
    assert _is_local(route)


@pytest.mark.parametrize(
    ("alias", "route", "destination"),
    [
        # A hosted server under a local prefix (ADR-0021).
        (
            Alias.RERANK,
            Route("hosted_vllm/some-reranker", "https://rerank.example.com/v1"),
            "hosted_vllm at https://rerank.example.com/v1",
        ),
        (Alias.RERANK, Route("hosted_vllm/some-reranker"), "hosted_vllm"),
        # The placeholder's variable, removed in task 5.5.
        (
            Alias.RERANK,
            Route("hosted_vllm/some-reranker", "os.environ/VLLM_API_BASE"),
            "hosted_vllm at os.environ/VLLM_API_BASE",
        ),
        # Each local variable belongs to its own server.
        (
            Alias.RERANK,
            Route("hosted_vllm/some-reranker", "os.environ/OLLAMA_API_BASE"),
            "hosted_vllm at os.environ/OLLAMA_API_BASE",
        ),
        (
            Alias.EXPLAIN,
            Route("ollama_chat/some-chat-model", "https://ollama.example.com"),
            "ollama_chat at https://ollama.example.com",
        ),
        (
            Alias.EMBED,
            Route("ollama/some-embedder", "os.environ/RERANK_API_BASE"),
            "ollama at os.environ/RERANK_API_BASE",
        ),
    ],
)
def test_a_local_prefix_with_another_api_base_is_not_local(
    alias: Alias, route: Route, destination: str
) -> None:
    models = _dev_models() | {alias.value: route}
    assert egress_problems(models, _settings_default()) == [
        f"{alias.value} maps to {destination}, which isn't local, but isn't listed as external"
    ]
    assert egress_problems(models, _settings_default() | {alias}) == []
