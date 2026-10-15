"""The outcomes a recording run had, which a replay must reproduce (the 2.7 decision).

`evals/fixtures/llm/intake/outcomes.json`, next to the cassettes: per classification its answer,
per extraction its typed failure and every field that wasn't `ok`, with that field's result.
Values stay out of it; the report holds them.
"""

import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

from raindeer.evals.extraction.runner import ClassificationRecord, ExtractionRecord
from raindeer.evals.extraction.scoring import FieldResult

_FORMAT: Final = 1

Outcome = dict[str, Any]


def outcome_key(record: ClassificationRecord | ExtractionRecord) -> str:
    if isinstance(record, ClassificationRecord):
        return f"classify/{record.source}/{record.case.name}"
    return f"extract/{record.path}/{record.case.name}"


def outcome_of(record: ClassificationRecord | ExtractionRecord) -> Outcome:
    if isinstance(record, ClassificationRecord):
        result = record.result
        if result is None:
            return {"type": None, "draft": None, "failure": None, "error": record.error}
        return {
            "type": result.document_type.value if result.document_type else "other",
            "draft": result.draft,
            "failure": result.failure.value if result.failure else None,
            "error": None,
        }
    fields = {o.path: o.result.value for o in record.outcomes if o.result is not FieldResult.OK}
    return {"error": record.error, "fields": fields}


def outcomes_of(records: Iterable[ClassificationRecord | ExtractionRecord]) -> dict[str, Outcome]:
    return {outcome_key(record): outcome_of(record) for record in records}


def read_outcomes(path: Path) -> dict[str, Outcome]:
    """The recorded outcomes; empty before any recording."""
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != _FORMAT:
        raise ValueError(f"{path}: unknown format {data.get('format')!r}")
    outcomes: dict[str, Outcome] = data["outcomes"]
    return outcomes


def write_outcomes(path: Path, outcomes: dict[str, Outcome]) -> None:
    """Merge a recording run's outcomes into the file; a run limited to some documents or paths
    keeps the others' entries. Sorted, so the file is deterministic."""
    merged = read_outcomes(path) | outcomes
    data = {"format": _FORMAT, "outcomes": dict(sorted(merged.items()))}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)
