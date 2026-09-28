"""The package layout matches the repository structure in docs/implementation-plan.md."""

import importlib

import pytest

PLANNED_PACKAGES = [
    "raindeer.domain",
    "raindeer.commands",
    "raindeer.queries",
    "raindeer.db",
    "raindeer.api",
    "raindeer.worker",
    "raindeer.intake",
    "raindeer.engines",
    "raindeer.engines.deadlines",
    "raindeer.engines.rules",
    "raindeer.engines.scenarios",
    "raindeer.corpus",
    "raindeer.agents",
    "raindeer.prompts",
    "raindeer.drafts",
    "raindeer.llm",
    "raindeer.security",
    "raindeer.notifications",
]


@pytest.mark.parametrize("name", PLANNED_PACKAGES)
def test_planned_package_exists_with_docstring(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__, f"{name} needs a one-line module docstring"
