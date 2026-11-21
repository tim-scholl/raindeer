"""The LiteLLM mappings against the external-alias setting (ADR-0017, task 3.5; ADR-0021, task
5.5; ADR-0022, task 5.16).

Every alias whose provider isn't local must be in the default of RAINDEER_LLM_EXTERNAL_ALIASES
(the `Settings` default and `.env.example`), every approved alias must still map to the
provider the owner approved, and every hosted alias must map to a provider on ADR-0022's
allowlist with its key from that provider's variable. Provider names live here, not in
backend/src (ADR-0004).
"""

from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

from raindeer.config import Settings
from raindeer.llm.aliases import APPROVED_EXTERNAL_ALIASES, LOCAL_EXTERNAL_ALIASES, Alias

REPO = Path(__file__).resolve().parents[3]
LITELLM = REPO / "infra" / "litellm"
LITELLM_CONFIGS = sorted(LITELLM.glob("config.*.yaml"))
# The hosted mappings (ADR-0022): every alias on a hosted provider.
HOSTED_CONFIGS = ("config.dev.yaml", "config.showcase.yaml")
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
# The hosted providers ADR-0022 allows, each with the variable that holds its key (ADR-0012).
# A provider's own endpoint only: a hosted alias sets no api_base.
HOSTED_PROVIDERS = {
    "anthropic/": "os.environ/ANTHROPIC_API_KEY",
    "cerebras/": "os.environ/CEREBRAS_API_KEY",
    "mistral/": "os.environ/MISTRAL_API_KEY",
    "voyage/": "os.environ/VOYAGE_API_KEY",
}


class Route(NamedTuple):
    # The LiteLLM model string, e.g. `ollama_chat/<tag>`, and its api_base as written in the config.
    model: str
    api_base: str | None = None
    api_key: str | None = None


def _models(config: Path) -> dict[str, Route]:
    """Alias name to where LiteLLM sends it."""
    loaded = yaml.safe_load(config.read_text())
    return {
        entry["model_name"]: Route(
            entry["litellm_params"]["model"],
            entry["litellm_params"].get("api_base"),
            entry["litellm_params"].get("api_key"),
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


def hosted_problems(models: dict[str, Route]) -> list[str]:
    """What's wrong with the hosted aliases of this mapping (ADR-0022); empty when nothing is."""
    problems: list[str] = []
    for name, route in models.items():
        if _is_local(route):
            continue
        provider = route.model.split("/")[0] + "/"
        if provider not in HOSTED_PROVIDERS:
            problems.append(f"{name} maps to {_destination(route)}, which isn't on the allowlist")
        elif route.api_base is not None:
            problems.append(f"{name} sends {provider} requests to {route.api_base}")
        elif route.api_key != HOSTED_PROVIDERS[provider]:
            problems.append(f"{name} takes its {provider} key from {route.api_key}")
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


def test_the_mappings_are_local_dev_and_showcase() -> None:
    assert [config.name for config in LITELLM_CONFIGS] == [
        "config.dev.yaml",
        "config.local.yaml",
        "config.showcase.yaml",
    ]
    for config in LITELLM_CONFIGS:
        assert set(_models(config)) == {alias.value for alias in Alias}, config.name


@pytest.mark.parametrize("name", HOSTED_CONFIGS)
def test_every_alias_of_a_hosted_mapping_is_hosted(name: str) -> None:
    local = [alias for alias, route in _models(LITELLM / name).items() if _is_local(route)]
    assert local == []


@pytest.mark.parametrize("name", HOSTED_CONFIGS)
def test_a_hosted_mapping_caps_its_total_spend_and_keeps_text_out_of_logs(name: str) -> None:
    # ADR-0022's gateway cap (365 days, so the total) and ADR-0014's no-content logging.
    loaded = yaml.safe_load((LITELLM / name).read_text())
    settings = loaded["litellm_settings"]
    assert isinstance(settings["max_budget"], int | float) and settings["max_budget"] > 0
    assert settings["budget_duration"] == "365d"
    assert settings["turn_off_message_logging"] is True
    assert loaded["general_settings"]["store_prompts_in_spend_logs"] is False


# The gateway's output cap per Anthropic family (ADR-0022 amendment 2026-11-09, phase 9's D9):
# the app sends no max_tokens, so the gateway's value is the one Anthropic gets.
ANTHROPIC_MAX_TOKENS = {"anthropic/claude-sonnet-": 32_000, "anthropic/claude-haiku-": 16_000}


def test_every_anthropic_alias_drops_temperature_and_caps_its_output() -> None:
    # Every prompt sets temperature 0, which LiteLLM refuses for these models (task 9.1).
    checked: list[str] = []
    for config in LITELLM_CONFIGS:
        loaded = yaml.safe_load(config.read_text())
        for entry in loaded["model_list"]:
            params = entry["litellm_params"]
            if not params["model"].startswith("anthropic/"):
                continue
            where = f"{config.name}: {entry['model_name']}"
            caps = [
                tokens
                for family, tokens in ANTHROPIC_MAX_TOKENS.items()
                if params["model"].startswith(family)
            ]
            assert len(caps) == 1, f"{where}: no output cap for {params['model']}"
            assert "temperature" in params.get("additional_drop_params", []), where
            assert params.get("max_tokens") == caps[0], where
            checked.append(where)
    # explain, scenario, draft and verify on the showcase mapping; guards a vacuous pass.
    assert len(checked) == 4, checked


def test_every_hosted_alias_maps_to_an_allowed_provider_with_its_key() -> None:
    for config in LITELLM_CONFIGS:
        assert hosted_problems(_models(config)) == [], config.name


def test_the_local_mapping_matches_the_local_external_aliases() -> None:
    # Only raindeer-ocr is external on it.
    models = _local_models()
    external = {name for name, route in models.items() if not _is_local(route)}
    assert external == {alias.value for alias in LOCAL_EXTERNAL_ALIASES}


# --- the check fails where it should ---------------------------------------------------------


def _local_models() -> dict[str, Route]:
    return _models(LITELLM / "config.local.yaml")


def _dev_models() -> dict[str, Route]:
    return _models(LITELLM / "config.dev.yaml")


def test_check_fails_when_an_external_alias_is_removed_from_the_default() -> None:
    problems = egress_problems(_local_models(), LOCAL_EXTERNAL_ALIASES - {Alias.OCR})
    assert problems == [
        "raindeer-ocr maps to mistral, which isn't local, but isn't listed as external"
    ]


def test_check_fails_when_a_text_alias_moves_to_a_hosted_provider_unlisted() -> None:
    models = _local_models() | {Alias.EXPLAIN.value: Route("mistral/some-chat-model")}
    assert egress_problems(models, LOCAL_EXTERNAL_ALIASES) == [
        "raindeer-explain maps to mistral, which isn't local, but isn't listed as external"
    ]
    assert egress_problems(models, LOCAL_EXTERNAL_ALIASES | {Alias.EXPLAIN}) == []


def test_check_fails_when_the_approved_ocr_alias_is_remapped() -> None:
    models = _local_models() | {Alias.OCR.value: Route("azure_ai/some-ocr-model")}
    assert egress_problems(models, LOCAL_EXTERNAL_ALIASES) == [
        "raindeer-ocr is approved for mistral/ but maps to azure_ai/some-ocr-model"
    ]


def test_a_model_without_a_provider_prefix_is_not_local() -> None:
    models = _local_models() | {Alias.SMALL.value: Route("some-model")}
    assert len(egress_problems(models, LOCAL_EXTERNAL_ALIASES)) == 1


def test_the_reranker_maps_to_the_local_rerank_server() -> None:
    route = _local_models()[Alias.RERANK.value]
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
    models = _local_models() | {alias.value: route}
    assert egress_problems(models, LOCAL_EXTERNAL_ALIASES) == [
        f"{alias.value} maps to {destination}, which isn't local, but isn't listed as external"
    ]
    assert egress_problems(models, LOCAL_EXTERNAL_ALIASES | {alias}) == []


@pytest.mark.parametrize(
    ("route", "problem"),
    [
        (Route("openai/some-model", None, "os.environ/OPENAI_API_KEY"), "isn't on the allowlist"),
        (Route("some-model"), "isn't on the allowlist"),
        (
            Route(
                "cerebras/some-model", "https://proxy.example.com", "os.environ/CEREBRAS_API_KEY"
            ),
            "sends cerebras/ requests to https://proxy.example.com",
        ),
        (
            Route("voyage/some-embedder", None, "os.environ/MISTRAL_API_KEY"),
            "takes its voyage/ key from os.environ/MISTRAL_API_KEY",
        ),
        (Route("anthropic/some-model"), "takes its anthropic/ key from None"),
    ],
)
def test_the_hosted_check_fails_where_it_should(route: Route, problem: str) -> None:
    models = _dev_models() | {Alias.EXPLAIN.value: route}
    (found,) = hosted_problems(models)
    assert found.startswith("raindeer-explain") and problem in found
