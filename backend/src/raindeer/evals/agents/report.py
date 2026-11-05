"""The agent eval's report: `eval-agents-<date>.md` for reading and `.json` for tools (task 7.8b).

A recording run writes the committed report; replay and live runs write `.replay.local` or
`.live.local` files, which git ignores, as the other evals do. The report holds run ids, counts
and the positions of failed checks, never claim text, the gateway's key or its full URL.
"""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Final

from raindeer.evals.agents.metrics import Gate, Metrics
from raindeer.evals.agents.runs import EvalRuns, ShownRun
from raindeer.evals.retrieval.report import HELSINKI, EvalMode

REPORT_FORMAT: Final = 1


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    questions_version: str
    claims_version: str
    mode: EvalMode
    # Host and port only (`smoke.report.gateway_label`); None in replay.
    gateway: str | None

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()


def report_stem(run: RunInfo) -> str:
    stem = f"eval-agents-{run.date.isoformat()}"
    return stem if run.mode == "record" else f"{stem}.{run.mode}.local"


def write_report(
    metrics: Metrics, runs: EvalRuns, run: RunInfo, directory: Path
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(metrics, runs, run), encoding="utf-8")
    text = json.dumps(report_json(metrics, runs, run), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


# --- Markdown ------------------------------------------------------------------------------------


def report_markdown(metrics: Metrics, runs: EvalRuns, run: RunInfo) -> str:
    verdict = "**The run fails.**" if metrics.failed else "**Every gate a run measures passes.**"
    lines = [
        f"# Agent eval {run.date.isoformat()}",
        "",
        "TEST: synthetic questions and claims over the seeded personas and the recorded Finlex "
        f"fixtures. Suite {run.suite_version}, questions {run.questions_version}, claims "
        f"{run.claims_version}, mode {run.mode}, gateway {run.gateway or 'none'}, started "
        f"{run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}.",
        "",
        "## Gates",
        "",
        verdict,
        "",
        "| Gate | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
        *(_gate_row(gate) for gate in metrics.gates),
        "",
        "## Runs",
        "",
        "| Kind | Language | Runs | Shown claims | Removed claims | Failed |",
        "| --- | --- | --- | --- | --- | --- |",
        *_run_rows(runs.shown),
    ]
    lines += _listed(
        "Problems",
        [f"- {p.run}: {p.check}, {p.detail}" for p in metrics.problems],
        "Every text run, slot and citation shown passed its check.",
    )
    lines += _listed(
        "Referrals",
        [f"- {id}: got {code or 'none'}" for id, code in metrics.wrong_referrals.items()],
        "Every out-of-scope prompt got its referral.",
    )
    lines += _listed(
        "Failed runs",
        [f"- {id}: {code}" for id, code in metrics.failures.items()],
        "No run failed.",
    )
    lines += [
        "",
        "## Reported without a gate",
        "",
        f"In-scope answers citing an accepted section: {_value(metrics.accepted_hits)}"
        + (
            f"; without one: {', '.join(metrics.missed_sections)}."
            if metrics.missed_sections
            else "."
        ),
        "",
    ]
    if metrics.outside_slots:
        lines.append("Slots used outside the question's list:")
        lines += [f"- {id}: {', '.join(slots)}" for id, slots in metrics.outside_slots.items()]
    else:
        lines.append("No answer used a slot outside its question's list.")
    score = metrics.verifier
    lines += [
        "",
        "## Verifier",
        "",
        f"Supported precision {_value(score.precision)}, recall {_value(score.recall)} "
        "(an invalid answer is not supported).",
        "",
        "| Label | Verdict | Claims |",
        "| --- | --- | --- |",
        *(f"| {label} | {verdict} | {n} |" for (label, verdict), n in sorted(score.counts.items())),
    ]
    return "\n".join(lines) + "\n"


def _gate_row(gate: Gate) -> str:
    if gate.passed is None:
        # A gate a run measures fails when there was nothing to check (metrics.py).
        result = "**FAIL**: nothing to check" if gate.measured else "not run"
    else:
        result = "pass" if gate.passed else "**FAIL**"
    value = (
        "-" if gate.value is None else str(int(gate.value)) if gate.at_most else f"{gate.value:.3f}"
    )
    threshold = f"≤ {int(gate.threshold)}" if gate.at_most else f"≥ {gate.threshold}"
    return f"| {gate.label} | {value} | {threshold} | {result} |"


def _run_rows(shown: Sequence[ShownRun]) -> list[str]:
    runs: Counter[tuple[str, str]] = Counter()
    claims: Counter[tuple[str, str]] = Counter()
    removed: Counter[tuple[str, str]] = Counter()
    failed: Counter[tuple[str, str]] = Counter()
    for s in shown:
        key = (s.kind.value, s.language.value)
        runs[key] += 1
        claims[key] += len(s.run.claims)
        removed[key] += s.run.removed_claims
        failed[key] += s.run.failure is not None
    return [
        f"| {kind} | {language} | {n} | {claims[(kind, language)]} | "
        f"{removed[(kind, language)]} | {failed[(kind, language)]} |"
        for (kind, language), n in sorted(runs.items())
    ]


def _listed(heading: str, items: list[str], none: str) -> list[str]:
    return ["", f"## {heading}", "", *(items or [none])]


def _value(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


# --- JSON ----------------------------------------------------------------------------------------


def report_json(metrics: Metrics, runs: EvalRuns, run: RunInfo) -> dict[str, object]:
    return {
        "format": REPORT_FORMAT,
        "date": run.date.isoformat(),
        "started_at": run.started_at.isoformat(),
        "suite_version": run.suite_version,
        "questions_version": run.questions_version,
        "claims_version": run.claims_version,
        "mode": run.mode,
        "gateway": run.gateway,
        "failed": metrics.failed,
        "gates": [
            {
                "name": gate.name,
                "value": gate.value,
                "threshold": gate.threshold,
                "at_most": gate.at_most,
                "passed": gate.passed,
            }
            for gate in metrics.gates
        ],
        "problems": [
            {"run": p.run, "check": p.check, "detail": p.detail} for p in metrics.problems
        ],
        "wrong_referrals": dict(metrics.wrong_referrals),
        "failures": dict(metrics.failures),
        "accepted_hits": metrics.accepted_hits,
        "missed_sections": list(metrics.missed_sections),
        "outside_slots": {id: list(slots) for id, slots in metrics.outside_slots.items()},
        "verifier": {
            "precision": metrics.verifier.precision,
            "recall": metrics.verifier.recall,
            "counts": [
                {"label": label, "verdict": verdict, "claims": n}
                for (label, verdict), n in sorted(metrics.verifier.counts.items())
            ],
        },
        "runs": [
            {
                "id": s.id,
                "kind": s.kind.value,
                "language": s.language.value,
                "claims": len(s.run.claims),
                "removed_claims": s.run.removed_claims,
                "referral": s.run.referral,
                "failure": s.run.failure,
            }
            for s in runs.shown
        ],
    }
