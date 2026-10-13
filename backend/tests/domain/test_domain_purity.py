"""`domain/` and `engines/` are pure (AGENTS.md rule 8): they import only an allowlist of stdlib
modules, Pydantic, `domain/`, and an engine also `engines/`."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import raindeer.domain
import raindeer.engines

DOMAIN_DIR = Path(raindeer.domain.__file__).parent
ENGINES_DIR = Path(raindeer.engines.__file__).parent

# An allowlist, not a blocklist: a new import has to be added here on purpose.
ALLOWED_ROOTS = {
    "__future__",
    "annotated_types",
    "calendar",
    "collections",
    "dataclasses",
    "datetime",
    "decimal",
    "enum",
    "functools",
    "pydantic",
    "re",
    "secrets",
    "threading",
    "time",  # clock for UUIDv7 only; injectable
    "types",
    "typing",
    "uuid",
}

FORBIDDEN_AT_RUNTIME = [
    "raindeer.db",
    "raindeer.api",
    "raindeer.commands",
    "raindeer.worker",
    "raindeer.config",
    "sqlalchemy",
    "psycopg",
    "httpx",
    "fastapi",
    "procrastinate",
    "structlog",
]


def _within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def is_allowed(name: str, module: str) -> bool:
    if _within(name, "raindeer.domain"):
        return True
    if _within(module, "raindeer.engines") and _within(name, "raindeer.engines"):
        return True
    return name.split(".")[0] in ALLOWED_ROOTS


def forbidden_imports(source: str, module: str) -> list[str]:
    """Return every module imported by `source` (as module `module`) that is not allowed."""
    package = module.split(".")[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                names = [node.module or ""]
            else:
                base = package[: len(package) - (node.level - 1)]
                names = [".".join([*base, *([node.module] if node.module else [])])]
        else:
            continue
        found.extend(name for name in names if not is_allowed(name, module))
    return found


def module_name(path: Path) -> str:
    root = DOMAIN_DIR if path.is_relative_to(DOMAIN_DIR) else ENGINES_DIR
    relative = path.relative_to(root).with_suffix("").as_posix().replace("/", ".")
    return f"raindeer.{root.name}.{relative}"


DOMAIN_MODULES = sorted(DOMAIN_DIR.rglob("*.py"))
ENGINE_MODULES = sorted(ENGINES_DIR.rglob("*.py"))
PURE_MODULES = DOMAIN_MODULES + ENGINE_MODULES


def test_domain_and_engines_have_modules() -> None:
    assert len(DOMAIN_MODULES) >= 8
    assert any(module_name(p) == "raindeer.engines.crosscheck.__init__" for p in ENGINE_MODULES)


@pytest.mark.parametrize("path", PURE_MODULES, ids=module_name)
def test_module_imports_only_allowed_modules(path: Path) -> None:
    assert forbidden_imports(path.read_text(), module_name(path)) == []


@pytest.mark.parametrize(
    "source",
    [
        "import raindeer.db",
        "from raindeer.api import app",
        "from raindeer.commands import dispatch",
        "import raindeer.worker.tasks",
        "import sqlalchemy",
        "from httpx import AsyncClient",
        "import os",
        "from pathlib import Path",
        "import socket",
        "import structlog",
        "from .. import config",
        "from ..db import engine",
    ],
)
def test_checker_flags_forbidden_imports(source: str) -> None:
    assert forbidden_imports(source, "raindeer.domain.models") != []


@pytest.mark.parametrize(
    "source",
    [
        "from raindeer.domain.values import Money",
        "from .values import Money",
        "from . import values",
        "import pydantic",
    ],
)
def test_checker_allows_domain_and_pydantic(source: str) -> None:
    assert forbidden_imports(source, "raindeer.domain.models") == []


def test_only_engines_import_engines() -> None:
    source = "from raindeer.engines.crosscheck import cross_check"
    assert forbidden_imports(source, "raindeer.engines.rules.__init__") == []
    assert forbidden_imports(source, "raindeer.domain.models") != []


def test_importing_domain_and_engines_loads_no_io_or_other_layers() -> None:
    # A fresh interpreter, so the transitive import graph is checked, not just direct imports.
    modules = [module_name(p).removesuffix(".__init__") for p in PURE_MODULES]
    script = (
        "import importlib, sys\n"
        f"for m in {modules!r}: importlib.import_module(m)\n"
        f"print([m for m in {FORBIDDEN_AT_RUNTIME!r} if m in sys.modules])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
