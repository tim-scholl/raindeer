"""Only the corpus commands write the corpus tables (ADR-0020, AGENTS.md rule 2; task 5.7).

Scans every module under `src/raindeer`: outside `commands/corpus/`, no module that uses the
corpus repository calls one of its writes (`add_*`, `update_*`), and no module but the models,
the repository and the migrations names a corpus table or its row class (a write around the
repository). Tests seed through the repository and aren't scanned.
"""

import ast
import re
from pathlib import Path

import pytest

import raindeer
from raindeer.db.models import corpus as corpus_models
from raindeer.db.repositories.corpus import CorpusRepository

SRC = Path(raindeer.__file__).parent
REPOSITORY_MODULE = "raindeer.db.repositories.corpus"
WRITES = frozenset(name for name in vars(CorpusRepository) if name.startswith(("add_", "update_")))
ROW_CLASSES = frozenset(
    name
    for name, value in vars(corpus_models).items()
    if isinstance(value, type) and hasattr(value, "__tablename__")
)
TABLES = frozenset(getattr(corpus_models, name).__tablename__ for name in ROW_CLASSES)
# May name the tables: where they are defined, migrated and read or written.
TABLE_OWNERS = (
    "db/models/__init__.py",
    "db/models/corpus.py",
    "db/repositories/corpus.py",
    "db/migrations/",
)
WRITERS = ("commands/corpus/",)
SQL_WRITE = re.compile(
    rf"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+(?:{'|'.join(sorted(TABLES))})\b",
    re.IGNORECASE,
)


def modules() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def uses_the_repository(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (
            node.module == REPOSITORY_MODULE
            or any(f"{node.module}.{a.name}" == REPOSITORY_MODULE for a in node.names)
        ):
            return True
        if isinstance(node, ast.Import) and any(a.name == REPOSITORY_MODULE for a in node.names):
            return True
    return False


def repository_writes(tree: ast.Module) -> list[str]:
    return [
        f"{node.func.attr} (line {node.lineno})"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in WRITES
    ]


def table_names(tree: ast.Module) -> list[str]:
    """`metadata.tables["section_versions"]`, raw SQL writing a corpus table, or a row class."""
    found: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "tables"
            and isinstance(node.slice, ast.Constant)
            and node.slice.value in TABLES
        ):
            found.append(f"tables[{node.slice.value!r}] (line {node.lineno})")
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and SQL_WRITE.search(node.value)
        ):
            found.append(f"SQL (line {node.lineno})")
        elif isinstance(node, ast.Name) and node.id in ROW_CLASSES:
            found.append(f"{node.id} (line {node.lineno})")
        elif isinstance(node, ast.alias) and node.name in ROW_CLASSES:
            found.append(f"import {node.name}")
    return found


def test_the_scan_knows_the_corpus_tables_and_writes() -> None:
    assert {"section_versions", "corpus_events", "section_version_sources"} <= TABLES
    assert {"add_section_versions", "update_section_version", "add_event"} <= WRITES


@pytest.mark.parametrize("path", modules(), ids=relative)
def test_only_the_corpus_commands_write_the_corpus(path: Path) -> None:
    name = relative(path)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    if not name.startswith(WRITERS + TABLE_OWNERS) and uses_the_repository(tree):
        assert repository_writes(tree) == [], f"{name} writes the corpus outside its commands"
    if not name.startswith(TABLE_OWNERS):
        assert table_names(tree) == [], f"{name} names a corpus table"


def test_the_scan_catches_a_write_from_the_sync() -> None:
    sync = (SRC / "corpus" / "ingest.py").read_text(encoding="utf-8")
    mutated = ast.parse(
        sync
        + "\nfrom raindeer.db.repositories.corpus import CorpusRepository\n"
        + "async def _sneak(session):\n    await CorpusRepository(session).add_event(None)\n"
    )
    assert repository_writes(mutated) and uses_the_repository(mutated)
    assert uses_the_repository(ast.parse("from raindeer.db.repositories import corpus"))
    assert uses_the_repository(ast.parse("import raindeer.db.repositories.corpus"))
    assert table_names(ast.parse("insert(Base.metadata.tables['section_versions'])"))
    assert table_names(ast.parse("text('UPDATE section_versions SET valid_to = NULL')"))
    assert table_names(ast.parse("from raindeer.db.models import SectionVersionRow"))
