"""The LiteLLM mapping against the external-alias setting (ADR-0017, task 3.5).

Every alias whose provider isn't local must be in the default of RAINDEER_LLM_EXTERNAL_ALIASES
(the `Settings` default and `.env.example`), and every approved alias must still map to the
provider the owner approved. Provider names live here, not in backend/src (ADR-0004).
"""

from pathlib import Path

import yaml

from raindeer.config import Settings
from raindeer.llm.aliases import APPROVED_EXTERNAL_ALIASES, Alias

REPO = Path(__file__).resolve().parents[3]
LITELLM_CONFIGS = sorted((REPO / "infra" / "litellm").glob("config.*.yaml"))
ENV_EXAMPLE = REPO / "infra" / "compose" / ".env.example"

# Model servers the developer runs on their own network (ADR-0017).
LOCAL_PREFIXES = ("ollama/", "ollama_chat/", "hosted_vllm/")
# The provider each approved alias was approved for. raindeer-ocr: Mistral OCR under zero data
# retention (owner, 2026-10-07).
APPROVED_PROVIDERS = {Alias.OCR: "mistral/"}


def _models(config: Path) -> dict[str, str]:
    """Alias name to the LiteLLM model string, e.g. `ollama_chat/<tag>`."""
    loaded = yaml.safe_load(config.read_text())
    return {entry["model_name"]: entry["litellm_params"]["model"] for entry in loaded["model_list"]}


def _is_local(model: str) -> bool:
    # A model without a provider prefix goes to LiteLLM's default provider: not local.
    return model.startswith(LOCAL_PREFIXES)


def egress_problems(models: dict[str, str], external: frozenset[Alias]) -> list[str]:
    """What's wrong with `external` as the default for this mapping; empty when nothing is."""
    problems = [
        f"{name} maps to {model.split('/')[0]}, which isn't local, but isn't listed as external"
        for name, model in models.items()
        if not _is_local(model) and name not in {alias.value for alias in external}
    ]
    problems += [
        f"{alias.value} is approved for {provider} but maps to {models[alias.value]}"
        for alias, provider in APPROVED_PROVIDERS.items()
        if alias.value in models and not models[alias.value].startswith(provider)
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


def _dev_models() -> dict[str, str]:
    return _models(REPO / "infra" / "litellm" / "config.dev.yaml")


def test_check_fails_when_an_external_alias_is_removed_from_the_default() -> None:
    problems = egress_problems(_dev_models(), _settings_default() - {Alias.OCR})
    assert problems == [
        "raindeer-ocr maps to mistral, which isn't local, but isn't listed as external"
    ]


def test_check_fails_when_a_text_alias_moves_to_a_hosted_provider_unlisted() -> None:
    models = _dev_models() | {Alias.EXPLAIN.value: "mistral/some-chat-model"}
    assert egress_problems(models, _settings_default()) == [
        "raindeer-explain maps to mistral, which isn't local, but isn't listed as external"
    ]
    assert egress_problems(models, _settings_default() | {Alias.EXPLAIN}) == []


def test_check_fails_when_the_approved_ocr_alias_is_remapped() -> None:
    models = _dev_models() | {Alias.OCR.value: "azure_ai/some-ocr-model"}
    assert egress_problems(models, _settings_default()) == [
        "raindeer-ocr is approved for mistral/ but maps to azure_ai/some-ocr-model"
    ]


def test_a_model_without_a_provider_prefix_is_not_local() -> None:
    models = _dev_models() | {Alias.SMALL.value: "some-model"}
    assert len(egress_problems(models, _settings_default())) == 1
