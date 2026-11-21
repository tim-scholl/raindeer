"""The pure corpus modules (ADR-0020, task 5.4): `corpus.akn` and `corpus.history` import only an
allowlist of stdlib modules, `lxml`, Pydantic, `domain/` and each other, and never read the clock.
5.8 added `corpus.references`, 5.9 `corpus.chunking`, 5.10 `corpus.search`. The checker is the
one `engines/` uses (`tests/engines/test_engines_pure.py`), with this package's allowlist."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import raindeer.corpus

CORPUS_DIR = Path(raindeer.corpus.__file__).parent
PURE_MODULES = [
    "raindeer.corpus.akn",
    "raindeer.corpus.history",
    "raindeer.corpus.references",
    "raindeer.corpus.chunking",
    "raindeer.corpus.search",
    "raindeer.corpus.diff",
]

# An allowlist, not a blocklist: a new import has to be added here on purpose. No `time`,
# `random`, `os` or `pathlib`: no clock, no randomness, no files.
ALLOWED_ROOTS = {
    "__future__",
    "collections",
    "dataclasses",
    "datetime",
    "difflib",  # the law diff (13.2)
    "enum",
    "functools",
    "hashlib",  # content hashes (5.4)
    "itertools",
    "json",  # the canonical form a content hash is taken of
    "re",
    "typing",
    "uuid",  # ids as types only; new ids come from `domain.ids` (5.10)
    "lxml",  # XML parsing with entities, DTDs and network off (5.3)
    "pydantic",
}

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
    "raindeer.corpus.finlex",
    "raindeer.corpus.snapshots",
    "sqlalchemy",
    "psycopg",
    "httpx",
    "httpx2",
    "http.client",
    "urllib.request",
    "boto3",
    "structlog",
]


def _within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def is_allowed(name: str) -> bool:
    if _within(name, "raindeer.domain") or name in PURE_MODULES:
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


def source_of(module: str) -> str:
    return (CORPUS_DIR / f"{module.rsplit('.', 1)[1]}.py").read_text()


@pytest.mark.parametrize("module", PURE_MODULES)
def test_pure_module_imports_only_allowed_modules_and_reads_no_clock(module: str) -> None:
    assert violations(source_of(module), module) == []


@pytest.mark.parametrize(
    "source",
    [
        "import raindeer.db",
        "from raindeer.db.repositories.corpus import CorpusRepository",
        "from raindeer.corpus.finlex import FinlexClient",
        "from .snapshots import CorpusSnapshotStore",
        "from raindeer.commands import dispatch",
        "import raindeer.config",
        "from httpx2 import AsyncClient",
        "import os",
        "from pathlib import Path",
        "import gzip",
        "import time",
        "import random",
        "today = date.today()",
        "now = datetime.now(tz)",
    ],
)
def test_checker_flags_impure_code(source: str) -> None:
    assert violations(source, "raindeer.corpus.history") != []


@pytest.mark.parametrize(
    "source",
    [
        "from raindeer.corpus.akn import ParsedStatute",
        "from .akn import ParsedSection",
        "from raindeer.domain.corpus import SectionKey",
        "from lxml import etree",
        "from pydantic import model_validator",
        "import hashlib",
        "from datetime import date, timedelta",
        "day = date.fromisoformat('2026-10-27')",
    ],
)
def test_checker_allows_pure_code(source: str) -> None:
    assert violations(source, "raindeer.corpus.history") == []


def test_importing_the_pure_modules_loads_no_io_or_other_layers() -> None:
    # A fresh interpreter, so the transitive import graph is checked, including `lxml`'s.
    script = (
        "import importlib, sys\n"
        f"for m in {PURE_MODULES!r}: importlib.import_module(m)\n"
        f"print([m for m in {FORBIDDEN_AT_RUNTIME!r} if m in sys.modules])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
