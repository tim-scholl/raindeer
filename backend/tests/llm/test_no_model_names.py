"""Code names role aliases only, and only in `llm/aliases.py` (ADR-0004, ADR-0013, AGENTS 4)."""

import re
from pathlib import Path

from raindeer.llm.aliases import Alias

SRC = Path(__file__).resolve().parents[2] / "src"
ALIASES_FILE = SRC / "raindeer" / "llm" / "aliases.py"

# `raindeer-*` strings that aren't model aliases.
NOT_ALIASES = {
    "raindeer-api",  # the OIDC audience (ADR-0010)
    "raindeer-notifier",  # the Keycloak client that reads email addresses (ADR-0019)
    "raindeer-dev",  # the dev realm's password-grant client the seed command uses (ADR-0010)
    "raindeer-test",  # the uuid5 name prefix of TEST objects' made-up ids (evals.rules.support)
}

# Model families and provider names that must not appear in backend/src. Matched
# case-insensitively as substrings. The bare word "openai" is allowed: it's the SDK's import name.
FORBIDDEN_NAMES = [
    "ollama",
    "mistral",
    "mixtral",
    "qwen",
    "gemma",
    "llama",
    "gpt-",
    "claude",
    "anthropic",
    "gemini",
    "deepseek",
    "cohere",
    "cerebras",
    "vllm",
    "bge-",
    "voyage",
    "jina",
    "groq",
    "openrouter",
    "bedrock",
    "text-embedding",
    "openai/",
]

ALIAS_PATTERN = re.compile(r"raindeer-[a-z][a-z-]*")


def _source_files() -> list[Path]:
    return [p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts]


def test_scan_sees_the_aliases_file() -> None:
    files = _source_files()
    assert ALIASES_FILE in files
    assert all(alias.value in ALIASES_FILE.read_text() for alias in Alias)


def test_no_alias_string_outside_the_aliases_file() -> None:
    hits = [
        f"{path.relative_to(SRC)}: {match}"
        for path in _source_files()
        if path != ALIASES_FILE
        for match in ALIAS_PATTERN.findall(path.read_text(errors="ignore"))
        if match not in NOT_ALIASES
    ]
    assert hits == []


def test_no_model_or_provider_name_in_src() -> None:
    hits = [
        f"{path.relative_to(SRC)}: {name}"
        for path in _source_files()
        for name in FORBIDDEN_NAMES
        if name in path.read_text(errors="ignore").lower()
    ]
    assert hits == []
