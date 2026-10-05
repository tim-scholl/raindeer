"""The smoke report: `smoke-models-<date>.md` for reading and `.json` for tools.

The JSON holds results, counts and the gateway's host only: never a key, a full URL or a
header. Model answers appear only for the Finnish check (for the owner's rating) and for failed
checks; every input is synthetic, so answers hold no personal data.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from raindeer.config import LlmReplayMode
from raindeer.llm.aliases import Alias
from raindeer.llm.smoke.runner import CaseResult
from raindeer.llm.smoke.suite import Check

HELSINKI = ZoneInfo("Europe/Helsinki")
REPORT_FORMAT = 1


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    mode: LlmReplayMode
    # Host and port only (`gateway_label`).
    gateway: str | None
    # The aliases the run was limited to, in `Alias` order; None for all.
    aliases: tuple[Alias, ...] | None

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()


def gateway_label(base_url: str | None) -> str | None:
    """Host and port of the gateway URL, without credentials, path or query."""
    if base_url is None:
        return None
    parts = urlsplit(base_url)
    if parts.hostname is None:
        return None
    try:
        port = parts.port
    except ValueError:
        port = None
    return parts.hostname if port is None else f"{parts.hostname}:{port}"


def report_json(results: Sequence[CaseResult], run: RunInfo) -> dict[str, object]:
    return {
        "report": "smoke-models",
        "format": REPORT_FORMAT,
        "test_data": "TEST: every input is synthetic and fictional",
        "date": run.date.isoformat(),
        "started_at": run.started_at.astimezone(HELSINKI).isoformat(),
        "suite_version": run.suite_version,
        "mode": run.mode,
        "gateway": run.gateway,
        "aliases": None if run.aliases is None else [alias.value for alias in run.aliases],
        "summary": _counts(results),
        "results": [
            {
                "alias": r.alias.value,
                "check": None if r.check is None else r.check.value,
                "level": r.level,
                "outcome": r.outcome,
                "reason": r.reason,
                "latency_seconds": round(r.latency_seconds, 3),
                "attempts": r.attempts,
                "retries": r.retries,
                "error_class": r.error_class,
                "reported_model": r.model,
                "output": r.output,
            }
            for r in results
        ],
    }


def report_markdown(results: Sequence[CaseResult], run: RunInfo) -> str:
    aliases = "all" if run.aliases is None else ", ".join(a.value for a in run.aliases)
    lines = [
        f"# Model smoke report {run.date.isoformat()}",
        "",
        "TEST: every input is synthetic and fictional. "
        f"Suite {run.suite_version}, mode {run.mode}, gateway {run.gateway or 'not set'}, "
        f"started {run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}. "
        f"Aliases: {aliases}.",
        "",
        "Required checks decide the exit code; informational ones inform the model choice. "
        "An error is a model call that failed (its class is shown), not a wrong answer.",
        "",
        "## Summary",
        "",
        "| Alias | Required | Informational |",
        "| --- | --- | --- |",
    ]
    for alias in dict.fromkeys(r.alias for r in results):
        rows = [r for r in results if r.alias == alias]
        if rows[0].outcome == "skip":
            lines.append(f"| {alias.value} | skipped: {_cell(rows[0].reason)} | — |")
            continue
        required = _level_cell([r for r in rows if r.level == "required"])
        informational = _level_cell([r for r in rows if r.level == "informational"])
        lines.append(f"| {alias.value} | {required} | {informational} |")
    lines += [
        "",
        "## Checks",
        "",
        "| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        result = r.outcome if r.error_class is None else f"{r.outcome}: {r.error_class}"
        lines.append(
            f"| {r.alias.value} | {'—' if r.check is None else r.check.value} "
            f"| {r.level or '—'} | {result} | {_cell(r.reason)} "
            f"| {r.latency_seconds:.2f} | {r.attempts} | {r.retries} |"
        )
    finnish = [r for r in results if r.check == Check.FINNISH and r.output is not None]
    if finnish:
        lines += ["", "## Finnish outputs for rating"]
        for r in finnish:
            lines += ["", f"### {r.alias.value} ({r.level}, {r.outcome})", "", _quote(r.output)]
    failed = [r for r in results if r.outcome == "fail" and r.check != Check.FINNISH and r.output]
    if failed:
        lines += ["", "## Answers of failed checks"]
        for r in failed:
            check = "—" if r.check is None else r.check.value
            lines += ["", f"### {r.alias.value} {check} ({r.level})", "", _quote(r.output)]
    return "\n".join(lines) + "\n"


def write_report(results: Sequence[CaseResult], run: RunInfo, directory: Path) -> tuple[Path, Path]:
    """Write both files; the names carry the Helsinki date and the aliases a run was limited to."""
    stem = f"smoke-models-{run.date.isoformat()}"
    if run.aliases is not None:
        stem += "-" + "-".join(alias.name.lower() for alias in run.aliases)
    directory.mkdir(parents=True, exist_ok=True)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(results, run), encoding="utf-8")
    json_path.write_text(
        json.dumps(report_json(results, run), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return markdown_path, json_path


def _counts(results: Sequence[CaseResult]) -> dict[str, int]:
    counts = {outcome: 0 for outcome in ("pass", "fail", "skip", "error")}
    for r in results:
        counts[r.outcome] += 1
    counts["required_not_passed"] = sum(
        r.level == "required" and r.outcome in ("fail", "error") for r in results
    )
    return counts


def _level_cell(rows: Sequence[CaseResult]) -> str:
    if not rows:
        return "—"
    passed = sum(r.outcome == "pass" for r in rows)
    parts = [f"{passed}/{len(rows)} pass"]
    for outcome in ("fail", "error"):
        count = sum(r.outcome == outcome for r in rows)
        if count:
            parts.append(f"{count} {outcome}")
    return ", ".join(parts)


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _quote(text: str | None) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in (text or "").splitlines())
