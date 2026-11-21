"""The agent eval's report: `eval-agents-<date>.md` for reading and `.json` for tools (tasks 7.8b,
7.16): the gates, the runs and their code checks per agent and language, the verifier, and the
calls and tokens per alias, and the owner's rating (task 7.16b).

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

from raindeer.evals.agents.metrics import Gate, GroupChecks, Metrics
from raindeer.evals.agents.rating import OwnerRating
from raindeer.evals.agents.runs import EvalRuns, ShownRun
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.retrieval.report import HELSINKI, EvalMode

REPORT_FORMAT: Final = 3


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
    metrics: Metrics,
    runs: EvalRuns,
    run: RunInfo,
    directory: Path,
    usage: UsageTally | None = None,
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    tally = usage or UsageTally()
    markdown_path.write_text(report_markdown(metrics, runs, run, tally), encoding="utf-8")
    text = json.dumps(report_json(metrics, runs, run, tally), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


# --- Markdown ------------------------------------------------------------------------------------


def report_markdown(
    metrics: Metrics, runs: EvalRuns, run: RunInfo, usage: UsageTally | None = None
) -> str:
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
        "The code checks per agent and language: the share of text runs without a digit, of "
        "value slots resolved, of citations valid (`-`: nothing to check).",
        "",
        "| Kind | Language | Runs | Shown claims | Removed claims | Failed | Digit-free | Slots "
        "| Citations |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        *_run_rows(runs.shown, metrics.groups),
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
    lines += [
        "",
        "In-scope questions referred: "
        + (
            ", ".join(f"{id} ({code})" for id, code in metrics.in_scope_referrals.items())
            if metrics.in_scope_referrals
            else "none"
        )
        + ".",
    ]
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
    lines += _language_lines(metrics)
    lines += _owner_lines(metrics.owner_rating)
    lines += _usage_lines(usage or UsageTally())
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


def _run_rows(shown: Sequence[ShownRun], groups: Sequence[GroupChecks]) -> list[str]:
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
    checks = {(g.kind, g.language): g for g in groups}
    rows = []
    for (kind, language), n in sorted(runs.items()):
        row = (
            f"| {kind} | {language} | {n} | {claims[(kind, language)]} | "
            f"{removed[(kind, language)]} | {failed[(kind, language)]} |"
        )
        group = checks.get((kind, language))
        if group is not None:
            shares = (group.text_runs_without_digit, group.slots_resolved, group.citations_valid)
            row += "".join(f" {_value(share)} |" for share in shares)
        rows.append(row)
    return rows


def _language_lines(metrics: Metrics) -> list[str]:
    lines = [
        "",
        "## Per language",
        "",
        "The referral and verifier gates' figures over each language's prompts and claims.",
        "",
        "| Language | Out-of-scope referred | In-scope referred | Verifier supported precision |",
        "| --- | --- | --- | --- |",
    ]
    lines += [
        f"| {f.language} | {_value(f.out_of_scope_referred)} | {f.in_scope_referred} | "
        f"{_value(f.verifier_supported_precision)} |"
        for f in metrics.languages
    ]
    return lines


def _owner_lines(rating: OwnerRating | None) -> list[str]:
    lines = [
        "",
        "## Owner's rating",
        "",
    ]
    if rating is None or rating.value is None:
        reason = "not read" if rating is None else rating.reason
        return [*lines, f"Not scored: {reason}."]
    lines += [
        f"{rating.supported} of {rating.claims} shown claims in {rating.answers} sampled answers "
        f"rated supported: {_value(rating.value)} (`partly` counts as not supported; "
        "`evals/golden/agents/owner-rating.yaml`).",
        "",
        "| Language | Rated claims | Supported | Share |",
        "| --- | --- | --- | --- |",
    ]
    lines += [
        f"| {language} | {claims} | {supported} | {_value(supported / claims)} |"
        for language, (supported, claims) in rating.by_language.items()
    ]
    return lines


def _usage_lines(usage: UsageTally) -> list[str]:
    lines = [
        "",
        "## Calls and tokens",
        "",
        "Per alias, as the gateway's answers report them (a replay counts the recorded answers). "
        "The spend is estimated from these and the prices in `docs/local-environment.md`.",
        "",
    ]
    tally = usage.as_json()
    if not tally:
        return [*lines, "No model was called."]
    lines += ["| Alias | Calls | Prompt tokens | Completion tokens |", "| --- | --- | --- | --- |"]
    lines += [
        f"| {alias} | {u['calls']} | {u['prompt_tokens']} | {u['completion_tokens']} |"
        for alias, u in tally.items()
    ]
    return lines


def _listed(heading: str, items: list[str], none: str) -> list[str]:
    return ["", f"## {heading}", "", *(items or [none])]


def _value(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


# --- JSON ----------------------------------------------------------------------------------------


def report_json(
    metrics: Metrics, runs: EvalRuns, run: RunInfo, usage: UsageTally | None = None
) -> dict[str, object]:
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
        "in_scope_referrals": dict(metrics.in_scope_referrals),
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
        # Each labelled claim's verdict by id (None: invalid), so runs compare claim by claim.
        "verdicts": {
            id: None if verdict is None else verdict.value
            for id, verdict in sorted(runs.verdicts.items())
        },
        "groups": [
            {
                "kind": g.kind,
                "language": g.language,
                "text_runs_without_digit": g.text_runs_without_digit,
                "slots_resolved": g.slots_resolved,
                "citations_valid": g.citations_valid,
            }
            for g in metrics.groups
        ],
        "languages": [
            {
                "language": f.language,
                "out_of_scope_referred": f.out_of_scope_referred,
                "in_scope_referred": f.in_scope_referred,
                "verifier_supported_precision": f.verifier_supported_precision,
            }
            for f in metrics.languages
        ],
        "owner_rating": _owner_json(metrics.owner_rating),
        "usage": (usage or UsageTally()).as_json(),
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


def _owner_json(rating: OwnerRating | None) -> dict[str, object] | None:
    if rating is None:
        return None
    return {
        "value": rating.value,
        "answers": rating.answers,
        "claims": rating.claims,
        "supported": rating.supported,
        "unrated": rating.unrated,
        "stale": list(rating.stale),
        "by_language": {
            language: {"supported": supported, "claims": claims}
            for language, (supported, claims) in rating.by_language.items()
        },
        "reason": rating.reason,
    }
