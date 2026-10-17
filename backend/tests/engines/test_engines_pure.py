"""`engines/` is pure (AGENTS.md rule 8, ADR-0018): it imports only an allowlist of stdlib modules,
`domain/`, `engines/`, Pydantic, `holidays` and `dateutil`, and never reads the clock; today's
date is an argument. `domain/` has its own test (`tests/domain/test_domain_purity.py`)."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import raindeer.engines

ENGINES_DIR = Path(raindeer.engines.__file__).parent

# An allowlist, not a blocklist: a new import has to be added here on purpose. Unlike `domain/`,
# no `time`, `secrets` or `threading`: an engine has no clock and no randomness.
ALLOWED_ROOTS = {
    "__future__",
    "annotated_types",
    "bisect",
    "calendar",
    "collections",
    "dataclasses",
    "datetime",
    "decimal",
    "enum",
    "functools",
    "itertools",
    "math",
    "operator",
    "re",
    "types",
    "typing",
    "uuid",
    "zoneinfo",  # Europe/Helsinki for reminder times (task 4.4); reads tz data, not the clock
    "pydantic",
    "holidays",  # public holiday dates (ADR-0018 amendment); no I/O
    "dateutil",  # recurrence (ADR-0019, task 4.4)
}

# Calls that read the clock: `date.today()`, `datetime.now()`, `datetime.utcnow()`,
# `datetime.fromtimestamp(...)`, `date.fromtimestamp(...)`, `datetime.utcfromtimestamp(...)`.
CLOCK_CALLS = {"today", "now", "utcnow", "fromtimestamp", "utcfromtimestamp"}

FORBIDDEN_AT_RUNTIME = [
    "raindeer.db",
    "raindeer.api",
    "raindeer.commands",
    "raindeer.queries",
    "raindeer.worker",
    "raindeer.config",
    "raindeer.llm",
    "raindeer.intake",
    "raindeer.storage",
    "raindeer.notifications",
    "sqlalchemy",
    "psycopg",
    "httpx",
    "http.client",
    "urllib.request",
    "fastapi",
    "procrastinate",
    "structlog",
    "openai",
    "langfuse",
    "boto3",
]


def _within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def is_allowed(name: str) -> bool:
    if _within(name, "raindeer.domain") or _within(name, "raindeer.engines"):
        return True
    return name.split(".")[0] in ALLOWED_ROOTS


def violations(source: str, module: str) -> list[str]:
    """Every import of `source` (as module `module`) that isn't allowed, and every clock call."""
    package = module.split(".")[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend(a.name for a in node.names if not is_allowed(a.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                name = node.module or ""
            else:
                base = package[: len(package) - (node.level - 1)]
                name = ".".join([*base, *([node.module] if node.module else [])])
            if not is_allowed(name):
                found.append(name)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in CLOCK_CALLS
        ):
            found.append(f"{ast.unparse(node.func)}()")
    return found


def module_name(path: Path) -> str:
    relative = path.relative_to(ENGINES_DIR).with_suffix("").as_posix().replace("/", ".")
    return f"raindeer.engines.{relative}"


ENGINE_MODULES = sorted(ENGINES_DIR.rglob("*.py"))


def test_the_engine_modules_are_found() -> None:
    names = {module_name(p) for p in ENGINE_MODULES}
    assert {
        "raindeer.engines.crosscheck.__init__",
        "raindeer.engines.deadlines.calendar",
        "raindeer.engines.deadlines.sources",
    } <= names


@pytest.mark.parametrize("path", ENGINE_MODULES, ids=module_name)
def test_engine_imports_only_allowed_modules_and_reads_no_clock(path: Path) -> None:
    assert violations(path.read_text(), module_name(path)) == []


@pytest.mark.parametrize(
    "source",
    [
        "import raindeer.db",
        "from raindeer.db.session import session",
        "from raindeer.commands import dispatch",
        "from raindeer.llm.client import LlmClient",
        "import raindeer.config",
        "import sqlalchemy",
        "from httpx import AsyncClient",
        "import os",
        "from pathlib import Path",
        "import socket",
        "import time",
        "from time import monotonic",
        "import secrets",
        "import random",
        "from ...db import engine",
        "from ... import config",
        "today = date.today()",
        "now = datetime.now(tz)",
        "now = datetime.datetime.utcnow()",
        "at = datetime.fromtimestamp(0)",
    ],
)
def test_checker_flags_impure_code(source: str) -> None:
    assert violations(source, "raindeer.engines.deadlines.calendar") != []


@pytest.mark.parametrize(
    "source",
    [
        "from raindeer.domain.models import Deadline",
        "from raindeer.engines.deadlines.calendar import next_business_day",
        "from .calendar import add_days",
        "from . import sources",
        "from ..crosscheck import cross_check",
        "import holidays",
        "from dateutil.rrule import rrule",
        "from pydantic import BaseModel",
        "from datetime import date, timedelta",
        "from zoneinfo import ZoneInfo",
        "day = date.fromisoformat('2026-10-16')",
        "day = today + timedelta(days=1)",
    ],
)
def test_checker_allows_pure_code(source: str) -> None:
    assert violations(source, "raindeer.engines.deadlines.calendar") == []


def test_importing_engines_loads_no_io_or_other_layers() -> None:
    # A fresh interpreter, so the transitive import graph is checked, including what `holidays`
    # imports. `holidays` reads only its own bundled data: its version from package metadata at
    # import (which loads `socket` through `email`; no connection is made, so `socket` isn't
    # listed) and its Finnish translation catalogue once per year built.
    modules = [module_name(p).removesuffix(".__init__") for p in ENGINE_MODULES]
    script = (
        "import importlib, sys\n"
        f"for m in {modules!r}: importlib.import_module(m)\n"
        f"print([m for m in {FORBIDDEN_AT_RUNTIME!r} if m in sys.modules])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
