"""The extraction report: `eval-extraction-<date>.md` for reading and `.json` for tools.

A full recording run writes the committed baseline, `eval-extraction-<date>.{md,json}`. Replay,
live and partial runs write `.replay.local`, `.live.local` or `.partial.local` files, which git
ignores, so the eval-runner's replay never overwrites the baseline. The report holds golden
values and the model's answers for the fields it got wrong: every document is synthetic. Never a
key, a full gateway URL or a header.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Final, Literal
from zoneinfo import ZoneInfo

from raindeer.domain.kinds import DocumentType
from raindeer.evals.extraction.metrics import Counts, FieldCounts, Latency, Metrics
from raindeer.evals.extraction.runner import EVAL_PATHS, ClassificationRecord, EvalPath

HELSINKI: Final = ZoneInfo("Europe/Helsinki")
REPORT_FORMAT: Final = 1
EvalMode = Literal["replay", "record", "live"]

PATH_LABELS: Final[dict[EvalPath, str]] = {
    "text_layer": "text layer (PDFs)",
    "ocr_hosted": "hosted OCR + text",
    "ocr_vision": "vision transcription + text",
    "vision_hosted": "direct vision, hosted OCR grounding",
    "vision_vision": "direct vision, vision transcription grounding",
}


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    mode: EvalMode
    # Host and port only (`smoke.report.gateway_label`); None in replay.
    gateway: str | None
    # The golden document ids a run was limited to; None for all.
    documents: tuple[str, ...] | None
    paths: tuple[EvalPath, ...]
    # Every `name/version` of a prompt that answered.
    prompts: tuple[str, ...]

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()

    @property
    def complete(self) -> bool:
        return self.documents is None and set(self.paths) == set(EVAL_PATHS)


def report_stem(run: RunInfo) -> str:
    stem = f"eval-extraction-{run.date.isoformat()}"
    if run.mode != "record":
        return f"{stem}.{run.mode}.local"
    return stem if run.complete else f"{stem}.partial.local"


def write_report(metrics: Metrics, run: RunInfo, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(metrics, run), encoding="utf-8")
    text = json.dumps(report_json(metrics, run), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


# --- JSON --------------------------------------------------------------------------------------


def _counts_json(counts: Counts) -> dict[str, object]:
    return {
        "ok": counts.ok,
        "review": counts.review,
        "correct_null": counts.correct_null,
        "wrong": counts.wrong,
        "missing": counts.missing,
        "total": counts.total,
        "correct": counts.correct,
        "accuracy": _rounded(counts.accuracy),
    }


def _field_counts_json(counts: FieldCounts) -> dict[str, object]:
    return {"fields": _counts_json(counts.fields), "critical": _counts_json(counts.critical)}


def _latency_json(latency: Latency) -> dict[str, object]:
    return {
        "count": latency.count,
        "median": round(latency.median, 2),
        "p90": round(latency.p90, 2),
        "max": round(latency.max, 2),
    }


def report_json(metrics: Metrics, run: RunInfo) -> dict[str, object]:
    return {
        "report": "eval-extraction",
        "format": REPORT_FORMAT,
        "test_data": "TEST: every document is synthetic and fictional",
        "date": run.date.isoformat(),
        "started_at": run.started_at.astimezone(HELSINKI).isoformat(timespec="seconds"),
        "suite_version": run.suite_version,
        "mode": run.mode,
        "gateway": run.gateway,
        "complete": run.complete,
        "documents": None if run.documents is None else list(run.documents),
        "paths": list(run.paths),
        "default_path": metrics.default_path,
        "prompts": list(run.prompts),
        "passed": not metrics.failed,
        "gates": [
            {
                "name": gate.name,
                "label": gate.label,
                "value": _rounded(gate.value),
                "threshold": gate.threshold,
                "kind": gate.kind,
                "passed": gate.passed,
            }
            for gate in metrics.gates
        ],
        "paths_summary": {
            path: {
                "documents": summary.documents,
                "failed": summary.failed,
                **_field_counts_json(summary.counts),
            }
            for path, summary in metrics.paths.items()
        },
        "classification": {
            source: {
                "correct": summary.correct,
                "total": summary.total,
                "accuracy": _rounded(summary.accuracy),
                "misses": [
                    {
                        "rendering": miss.case.name,
                        "want": _want(miss.case.golden.type, miss.case.golden.draft),
                        "got": _got(miss),
                        "error": miss.error,
                    }
                    for miss in summary.misses
                ],
            }
            for source, summary in metrics.classification.items()
        },
        "by_type": [
            {"type": doc_type.value, "path": path, **_field_counts_json(counts)}
            for (doc_type, path), counts in metrics.by_type.items()
        ],
        "by_field": [
            {"type": doc_type.value, "field": pattern, "path": path, **_counts_json(counts)}
            for (doc_type, pattern), by_path in metrics.by_field.items()
            for path, counts in by_path.items()
        ],
        "designs": [
            {
                "document": row.document_id,
                "design": row.design,
                "path": path,
                **_field_counts_json(c),
            }
            for row in metrics.designs
            for path, c in row.by_path.items()
        ],
        "findings": [
            {
                "rendering": rendering,
                "path": path,
                "field": outcome.path,
                "result": outcome.result.value,
                "critical": outcome.critical,
                "reasons": list(outcome.reasons),
                "expected": outcome.expected,
                "got": outcome.got,
            }
            for rendering, path, outcome in metrics.findings
        ],
        "errors": [
            {"stage": stage, "rendering": rendering, "where": where, "error": error}
            for stage, rendering, where, error in metrics.errors
        ],
        "latency_seconds": None
        if metrics.latency is None
        else {name: _latency_json(stats) for name, stats in metrics.latency.items()},
        "redaction": None
        if metrics.redaction is None
        else [
            {
                "source": row.source,
                "category": row.category.value,
                "level": row.level,
                "found": row.found,
                "redacted": row.redacted,
                "not_in_text": row.not_in_text,
                "recall": _rounded(row.recall),
                "leaks": [{"rendering": r, "value": v} for r, v in row.leaks],
            }
            for row in metrics.redaction
        ],
    }


# --- Markdown ----------------------------------------------------------------------------------


def report_markdown(metrics: Metrics, run: RunInfo) -> str:
    scope = "all documents and paths" if run.complete else _scope(run)
    verdict = "**All gates pass.**" if not metrics.failed else "**A gate fails.**"
    lines = [
        f"# Extraction eval {run.date.isoformat()}",
        "",
        "TEST: every document is synthetic and fictional. "
        f"Suite {run.suite_version}, mode {run.mode}, gateway {run.gateway or 'none'}, "
        f"started {run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}; "
        f"{scope}. Default image path: `{metrics.default_path}` "
        f"({PATH_LABELS[metrics.default_path]}).",
        "",
        "Extraction always uses the golden type, so field results don't depend on classification. "
        "A field is `ok`, `review` (flagged `needs_review`, not proposed), `wrong` (proposed with "
        "another value) or `missing` (left out, not flagged). Correct counts `ok` and the correct "
        "nulls: flagged fields the document doesn't have.",
        "",
        "## Gates",
        "",
        verdict,
        "",
        "| Gate | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
    ]
    for gate in metrics.gates:
        sign = "≥" if gate.kind == "min" else "≤"
        result = {True: "pass", False: "**FAIL**", None: "not run"}[gate.passed]
        lines.append(
            f"| {gate.label} | {_number(gate.value)} | {sign} {gate.threshold} | {result} |"
        )
    lines += _paths_section(metrics)
    lines += _classification_section(metrics)
    lines += _type_section(metrics)
    lines += _design_section(metrics)
    lines += _field_section(metrics)
    lines += _findings_section(metrics)
    lines += _redaction_section(metrics)
    lines += _latency_section(metrics)
    lines += _errors_section(metrics)
    if run.prompts:
        lines += ["", "## Prompts", "", ", ".join(f"`{prompt}`" for prompt in run.prompts)]
    return "\n".join(lines) + "\n"


def _paths_section(metrics: Metrics) -> list[str]:
    lines = [
        "",
        "## Paths",
        "",
        "The text layer runs on the born-digital PDFs, the image paths on the scans.",
        "",
        "| Path | Documents | Failed | Critical correct | Critical wrong | All correct "
        "| Review | Wrong | Missing | End to end, median (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for path, summary in metrics.paths.items():
        critical, fields = summary.counts.critical, summary.counts.fields
        end_to_end = metrics.latency.get(f"end to end {path}") if metrics.latency else None
        lines.append(
            f"| {PATH_LABELS[path]}{' (default)' if path == metrics.default_path else ''} "
            f"| {summary.documents} | {summary.failed} | {_ratio(critical)} | {critical.wrong} "
            f"| {_ratio(fields)} | {fields.review} ({fields.correct_null} correct null) "
            f"| {fields.wrong} | {fields.missing} "
            f"| {'—' if end_to_end is None else f'{end_to_end.median:.1f}'} |"
        )
    return lines


def _classification_section(metrics: Metrics) -> list[str]:
    lines = [
        "",
        "## Classification",
        "",
        "Type, draft flag and failure reason, out-of-scope documents included. The direct vision "
        "paths classify their grounding OCR text.",
        "",
        "| Text | Correct | Accuracy |",
        "| --- | --- | --- |",
    ]
    for source, summary in metrics.classification.items():
        lines.append(
            f"| {source} | {summary.correct}/{summary.total} | {_number(summary.accuracy)} |"
        )
    misses = [m for s in metrics.classification.values() for m in s.misses]
    if misses:
        lines += ["", "| Rendering | Text | Want | Got |", "| --- | --- | --- | --- |"]
        for miss in misses:
            lines.append(
                f"| {miss.case.name} | {miss.source} "
                f"| {_want(miss.case.golden.type, miss.case.golden.draft)} | {_got(miss)} |"
            )
    return lines


def _type_section(metrics: Metrics) -> list[str]:
    paths = [p for p in EVAL_PATHS if p in metrics.paths]
    lines = [
        "",
        "## Critical fields per type",
        "",
        "Correct / total, and wrong ones in brackets.",
        "",
        "| Type | " + " | ".join(paths) + " |",
        "| --- |" + " --- |" * len(paths),
    ]
    for doc_type in dict.fromkeys(t for t, _ in metrics.by_type):
        cells = []
        for path in paths:
            counts = metrics.by_type.get((doc_type, path))
            cells.append("—" if counts is None else _cell_counts(counts.critical))
        lines.append(f"| {doc_type.value} | " + " | ".join(cells) + " |")
    return lines


def _design_section(metrics: Metrics) -> list[str]:
    if not metrics.designs:
        return []
    paths = [p for p in EVAL_PATHS if any(p in row.by_path for row in metrics.designs)]
    lines = [
        "",
        "## Register extracts per design",
        "",
        "Plain and restyled design (task 3.3d) on the same golden values: all fields correct / "
        "total, wrong ones in brackets. The PDF on the text layer, the scan on each image path.",
        "",
        "| Document | Design | " + " | ".join(paths) + " |",
        "| --- | --- |" + " --- |" * len(paths),
    ]
    for row in metrics.designs:
        cells = [
            "—" if path not in row.by_path else _cell_counts(row.by_path[path].fields)
            for path in paths
        ]
        lines.append(f"| {row.document_id} | {row.design} | " + " | ".join(cells) + " |")
    return lines


def _field_section(metrics: Metrics) -> list[str]:
    if not metrics.by_field:
        return []
    paths = [p for p in EVAL_PATHS if p in metrics.paths]
    lines = [
        "",
        "## Fields not always ok",
        "",
        "Per field over its list items: ok / total, then review (r), wrong (w), missing (m).",
        "",
        "| Type | Field | " + " | ".join(paths) + " |",
        "| --- | --- |" + " --- |" * len(paths),
    ]
    for (doc_type, pattern), by_path in metrics.by_field.items():
        cells = []
        for path in paths:
            counts = by_path.get(path)
            if counts is None:
                cells.append("—")
                continue
            extra = [
                f"{n}{k}"
                for n, k in ((counts.review, "r"), (counts.wrong, "w"), (counts.missing, "m"))
                if n
            ]
            cells.append(f"{counts.ok}/{counts.total}" + (f" {' '.join(extra)}" if extra else ""))
        lines.append(f"| {doc_type.value} | `{pattern}` | " + " | ".join(cells) + " |")
    return lines


def _findings_section(metrics: Metrics) -> list[str]:
    if not metrics.findings:
        return []
    lines = [
        "",
        "## Fields not correct",
        "",
        "`!` marks a critical field. Correct nulls are left out. Validation empties a field it "
        "flags, so a `review` field shows nothing proposed whatever the model read.",
        "",
        "| Rendering | Path | Field | Result | Reasons | Expected | Proposed |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for rendering, path, outcome in metrics.findings:
        mark = "! " if outcome.critical else ""
        lines.append(
            f"| {rendering} | {path} | {mark}`{outcome.path}` | {outcome.result.value} "
            f"| {', '.join(outcome.reasons) or '—'} | {_value(outcome.expected)} "
            f"| {_value(outcome.got)} |"
        )
    return lines


def _redaction_section(metrics: Metrics) -> list[str]:
    if metrics.redaction is None:
        return []
    lines = [
        "",
        "## Redaction recall",
        "",
        "Golden values found in each text a model reads, and the share gone after redaction. "
        "Identifiers with `redact_identifiers` (intake, before every model call); names and "
        "addresses with `redact` (text to an external alias, ADR-0017; intake's aliases are "
        "local). A name counts as redacted when none of its words is left. Not in text: values "
        "the text doesn't hold as written.",
        "",
        "| Text | Category | Redaction | Found | Redacted | Recall | Not in text |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in metrics.redaction:
        lines.append(
            f"| {row.source} | {row.category.value} | {row.level} | {row.found} | {row.redacted} "
            f"| {_number(row.recall)} | {row.not_in_text} |"
        )
    leaks = [(row, leak) for row in metrics.redaction for leak in row.leaks]
    if leaks:
        lines += ["", "Left after redaction:", ""]
        for row, (rendering, value) in leaks:
            lines.append(f"- {row.source} {row.category.value}: {rendering}, `{value}`")
    return lines


def _latency_section(metrics: Metrics) -> list[str]:
    if metrics.latency is None:
        return ["", "## Latency", "", "Not measured: a replay answers from the cassettes."]
    lines = [
        "",
        "## Latency",
        "",
        "Seconds per document. OCR covers every page of a scan; end to end is OCR, "
        "classification and extraction. The two direct vision paths share one vision answer.",
        "",
        "| Stage | Count | Median | p90 | Max |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, stats in metrics.latency.items():
        lines.append(
            f"| {name} | {stats.count} | {stats.median:.1f} | {stats.p90:.1f} | {stats.max:.1f} |"
        )
    return lines


def _errors_section(metrics: Metrics) -> list[str]:
    if not metrics.errors:
        return []
    lines = [
        "",
        "## Typed failures",
        "",
        "Calls that ended the way the intake job maps to `extraction_failed`: their fields count "
        "as missing.",
        "",
        "| Stage | Rendering | Where | Error |",
        "| --- | --- | --- | --- |",
    ]
    for stage, rendering, where, error in metrics.errors:
        lines.append(f"| {stage} | {rendering} | {where} | {error} |")
    return lines


# --- Formatting --------------------------------------------------------------------------------


def _scope(run: RunInfo) -> str:
    documents = "all documents" if run.documents is None else ", ".join(run.documents)
    return f"limited to {documents} on {', '.join(run.paths)}"


def _rounded(value: float | int | None) -> float | int | None:
    return round(value, 4) if isinstance(value, float) else value


def _number(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def _ratio(counts: Counts) -> str:
    return f"{counts.correct}/{counts.total} ({_number(counts.accuracy)})"


def _cell_counts(counts: Counts) -> str:
    wrong = f" ({counts.wrong})" if counts.wrong else ""
    return f"{counts.correct}/{counts.total}{wrong}"


def _want(doc_type: DocumentType | None, draft: bool) -> str:
    name = "other" if doc_type is None else doc_type.value
    return f"{name}{' draft' if draft else ''}"


def _got(record: ClassificationRecord) -> str:
    if record.result is None:
        return f"failed: {record.error}"
    got = _want(record.result.document_type, record.result.draft)
    failure = record.result.failure
    return f"{got} → {failure.value}" if failure else got


def _value(value: object) -> str:
    if value is None:
        return "—"
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return "`" + text.replace("|", "\\|").replace("`", "'") + "`"
