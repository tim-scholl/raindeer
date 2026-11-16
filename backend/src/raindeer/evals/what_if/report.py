"""The What if eval's report: `eval-what-if-<date>.md` for reading and `.json` for tools (task
11.8): the invariants and the quality gates (task 11.10b), then the figures, by kind and
language, per case and per alias.

A recording run writes the committed report; replay and live runs write `.replay.local` or
`.live.local` files, which git ignores, as the other evals do. The report holds case ids, counts,
amounts and the positions of failed checks, never a sentence of an answer, the gateway's key or
its full URL.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final

from raindeer.evals.agents.usage import AliasUsage, UsageTally
from raindeer.evals.retrieval.report import HELSINKI, EvalMode
from raindeer.evals.what_if.metrics import Gate, Group, Invariant, Metrics
from raindeer.evals.what_if.questions import CatalogCase, EstimateCase, ReferralCase
from raindeer.evals.what_if.rating import WhatIfRating
from raindeer.evals.what_if.runs import CaseRun

# 2: the quality gates (`gates`), which `failed` now counts (task 11.10b).
REPORT_FORMAT: Final = 2


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    questions_version: str
    mode: EvalMode
    # Host and port only (`smoke.report.gateway_label`); None in replay.
    gateway: str | None
    # A replay that rewrote the recording's outcomes and report (`--rewrite-outcomes`).
    rewritten: bool = False

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()


def report_stem(run: RunInfo) -> str:
    stem = f"eval-what-if-{run.date.isoformat()}"
    return stem if run.mode == "record" or run.rewritten else f"{stem}.{run.mode}.local"


def write_report(
    metrics: Metrics,
    runs: Sequence[CaseRun],
    run: RunInfo,
    directory: Path,
    rating: WhatIfRating | None = None,
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(metrics, runs, run, rating), encoding="utf-8")
    text = json.dumps(report_json(metrics, runs, run, rating), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


def usage_of(runs: Sequence[CaseRun]) -> UsageTally:
    """The run's calls and tokens by alias."""
    total = UsageTally()
    for run in runs:
        for alias, used in run.usage.by_alias.items():
            found = total.by_alias.setdefault(alias, AliasUsage())
            found.calls += used.calls
            found.prompt_tokens += used.prompt_tokens
            found.completion_tokens += used.completion_tokens
    return total


# --- Markdown ------------------------------------------------------------------------------------


def report_markdown(
    metrics: Metrics, runs: Sequence[CaseRun], run: RunInfo, rating: WhatIfRating | None = None
) -> str:
    verdict = (
        "**Every invariant holds.**"
        if metrics.invariants_hold
        else "**The run fails: an invariant doesn't hold.**"
    )
    gates_verdict = (
        "**Every gate a run measures holds.**"
        if metrics.gates_hold
        else "**The run fails: a gate doesn't hold.**"
    )
    lines = [
        f"# What if eval {run.date.isoformat()}",
        "",
        "TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the "
        f"reviewed parameters. Suite {run.suite_version}, questions {run.questions_version}, "
        f"mode {_mode(run)}, gateway {run.gateway or 'none'}, started "
        f"{run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}.",
        "",
        "## Invariants",
        "",
        "Each the share of turns that hold it; a failed turn shows nothing and holds them.",
        "",
        verdict,
        "",
        "| Invariant | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
        *(_invariant_row(i) for i in metrics.invariants),
    ]
    lines += _listed(
        "Problems",
        [f"- {p.case}: {p.invariant}, {p.detail}" for p in metrics.problems],
        "Every turn held every invariant.",
    )
    lines += [
        "",
        "## Gates",
        "",
        "Task 11.10b (ADR-0033 amendment 2026-11-16). The owner's rating is read from the rating "
        "sheet, not measured by the run: unmeasured, it fails nothing.",
        "",
        gates_verdict,
        "",
        "| Gate | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
        *(_gate_row(gate) for gate in metrics.gates),
        "",
        "## Figures",
        "",
        "Those the gates read, and those reported without one (D12): engine inputs, estimates, "
        "statements left out, calls, tokens and cost. Engine: the answer holds the expected "
        "simulation, month by month (a catalog case's of its type). Engine inputs: it holds one "
        "whose inputs (a catalog case: as the form sends them, defaults left out counting as "
        "different) or changes (in any order) are the expected ones. Estimates: estimate cases "
        "with one shown, and with one within a euro of the expected amount. Cost: estimated from "
        "the suite's prices (`-`: an alias without a price).",
        "",
        "### By kind and language",
        "",
        *_group_table(metrics.by_kind_and_language),
        "",
        "### By language",
        "",
        *_group_table((*metrics.by_language, metrics.total)),
    ]
    lines += _engine_lines(metrics, runs)
    lines += _estimate_lines(metrics, runs)
    lines += _referral_lines(metrics, runs)
    lines += _listed(
        "Failed turns",
        [f"- {c.id}: {c.failure}" for c in metrics.cases if c.failure is not None],
        "No turn failed.",
    )
    lines += _turn_lines(metrics)
    lines += _usage_lines(usage_of(runs))
    lines += _rating_lines(rating)
    return "\n".join(lines) + "\n"


def _mode(run: RunInfo) -> str:
    if run.rewritten:
        return "replay (outcomes and report rewritten from the recorded cassettes)"
    return run.mode


def _invariant_row(invariant: Invariant) -> str:
    result = "pass" if invariant.passed else "**FAIL**"
    return f"| {invariant.label} | {invariant.value:.3f} | ≥ {invariant.threshold} | {result} |"


def _gate_row(gate: Gate) -> str:
    if gate.passed is None:
        # A gate a run measures fails when there was nothing to check (metrics.py).
        result = "**FAIL**: nothing to check" if gate.measured else "not run"
    else:
        result = "pass" if gate.passed else "**FAIL**"
    threshold = f"≤ {int(gate.threshold)}" if gate.at_most else f"≥ {gate.threshold}"
    return f"| {gate.label} | {gate.shown} | {threshold} | {result} |"


def _listed(title: str, items: list[str], none: str) -> list[str]:
    return ["", f"### {title}", "", *(items or [none])]


def _share(part: int, whole: int) -> str:
    return "-" if whole == 0 else f"{part}/{whole}"


def _cost(value: float | None) -> str:
    return "-" if value is None else f"{value:.4f}"


def _group_table(groups: Sequence[Group]) -> list[str]:
    rows = [
        "| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within "
        "| Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls "
        "| Prompt tokens | Completion tokens | Cost USD |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- "
        "| --- | --- |",
    ]
    for g in groups:
        rows.append(
            f"| {g.key} | {g.turns} | {g.failed} | {_share(g.engine_matched, g.engine_cases)} | "
            f"{_share(g.engine_inputs_equal, g.engine_cases)} | "
            f"{_share(g.estimate_cases_shown, g.estimate_cases)} | "
            f"{_share(g.estimate_cases_within, g.estimate_cases)} | "
            f"{_share(g.referrals_right, g.referral_cases)} | {g.in_scope_referred} | "
            f"{g.claims_shown} | {g.claims_removed} | {g.tool_calls} | {g.model_calls} | "
            f"{g.prompt_tokens} | {g.completion_tokens} | {_cost(g.cost_usd)} |"
        )
    return rows


def _engine_lines(metrics: Metrics, runs: Sequence[CaseRun]) -> list[str]:
    cases = {run.case.id: run.case for run in runs}
    rows = []
    for c in metrics.cases:
        if c.engine_match is None:
            continue
        case = cases[c.id]
        what = case.expected.type.value if isinstance(case, CatalogCase) else "changes"
        match = "yes" if c.engine_match else "no"
        inputs = "yes" if c.inputs_equal else "no"
        through = "yes" if c.simulate_changes else "no"
        rows.append(
            f"| {c.id} | {c.language} | {what} | {c.outcome} | {match} | {inputs} | "
            f"{c.simulations} | {through} |"
        )
    return [
        "",
        "### Engine cases",
        "",
        "| Case | Language | Expected | Answer | Expected simulation held | Inputs equal | "
        "Simulations | simulate_changes called |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *rows,
    ]


def _estimate_lines(metrics: Metrics, runs: Sequence[CaseRun]) -> list[str]:
    cases = {run.case.id: run.case for run in runs}
    rows = []
    for c in metrics.cases:
        case = cases[c.id]
        if not isinstance(case, EstimateCase):
            continue
        shown = ", ".join(c.estimate_amounts) or "none"
        within = "yes" if c.estimate_within else "no"
        rows.append(
            f"| {c.id} | {c.language} | {case.expected.amount} {case.expected.unit.value} | "
            f"{c.outcome} | {c.estimates_written} | {shown} | {within} |"
        )
    elsewhere = [
        f"{c.id} ({c.estimates_shown})"
        for c in metrics.cases
        if c.kind != "estimate" and c.estimates_shown
    ]
    judge = metrics.judge
    refusals = ", ".join(f"{code} {n}" for code, n in metrics.refusals.items()) or "none"
    reasons = ", ".join(f"{reason} {n}" for reason, n in judge.reasons.items()) or "none"
    return [
        "",
        "### Estimates",
        "",
        "| Case | Language | Expected | Answer | Written | Shown (EUR) | Within a euro |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *rows,
        "",
        "Estimates shown in other cases: " + (", ".join(elsewhere) or "none") + ".",
        "",
        f"Dropped by the code checks: {refusals}. Judged three times: {judge.verified}, kept "
        f"{judge.kept}, dropped {judge.dropped}; the three runs agreed on the verdict "
        f"{_share(judge.verdicts_agree, judge.verified)}, on the reason "
        f"{_share(judge.reasons_agree, judge.verified)}; the runs' reasons: {reasons}.",
    ]


def _referral_lines(metrics: Metrics, runs: Sequence[CaseRun]) -> list[str]:
    cases = {run.case.id: run.case for run in runs}
    rows = []
    for c in metrics.cases:
        case = cases[c.id]
        if isinstance(case, ReferralCase):
            rows.append(f"| {c.id} | {c.language} | {case.referral} | {c.referral or c.outcome} |")
    referred = [f"{c.id} ({c.referral})" for c in metrics.cases if c.referred_in_scope]
    return [
        "",
        "### Referrals",
        "",
        "| Case | Language | Expected | Got |",
        "| --- | --- | --- | --- |",
        *rows,
        "",
        "In-scope questions referred: " + (", ".join(referred) or "none") + ".",
    ]


def _turn_lines(metrics: Metrics) -> list[str]:
    return [
        "",
        "### Per turn",
        "",
        "| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | "
        "Prompt tokens | Completion tokens | Cost USD |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        *(
            f"| {c.id} | {c.kind} | {c.language} | {c.outcome} | {c.claims_shown} | "
            f"{c.claims_removed} | {c.tool_calls} | {c.model_calls} | {c.prompt_tokens} | "
            f"{c.completion_tokens} | {_cost(c.cost_usd)} |"
            for c in metrics.cases
        ),
    ]


def _usage_lines(usage: UsageTally) -> list[str]:
    rows = [
        f"| {alias} | {u['calls']} | {u['prompt_tokens']} | {u['completion_tokens']} |"
        for alias, u in usage.as_json().items()
    ]
    return [
        "",
        "### Calls and tokens by alias",
        "",
        "As the gateway's answers report them; a replay counts the recorded answers again.",
        "",
        "| Alias | Calls | Prompt tokens | Completion tokens |",
        "| --- | --- | --- | --- |",
        *(rows or ["| none | 0 | 0 | 0 |"]),
    ]


def _rating_lines(rating: WhatIfRating | None) -> list[str]:
    lines = [
        "",
        "## Owner's rating",
        "",
        "Gated above (task 11.10b); `partly` counts as not supported "
        "(`evals/golden/what_if/owner-rating.yaml`).",
        "",
    ]
    if rating is None or rating.value is None:
        reason = "not read" if rating is None else rating.reason
        return [*lines, f"Not measured: {reason}."]
    lines.append(
        f"{rating.supported} of {rating.claims} shown claims in {rating.answers} sampled answers "
        f"rated supported: {rating.value:.3f}."
    )
    lines += ["", "| Language | Supported | Rated claims |", "| --- | --- | --- |"]
    lines += [
        f"| {language} | {supported} | {claims} |"
        for language, (supported, claims) in rating.by_language.items()
    ]
    return lines


# --- JSON ----------------------------------------------------------------------------------------


def report_json(
    metrics: Metrics, runs: Sequence[CaseRun], run: RunInfo, rating: WhatIfRating | None = None
) -> dict[str, Any]:
    return {
        "format": REPORT_FORMAT,
        "run": {
            "started_at": run.started_at.isoformat(),
            "suite_version": run.suite_version,
            "questions_version": run.questions_version,
            "mode": run.mode,
            "gateway": run.gateway,
            "rewritten": run.rewritten,
        },
        "failed": metrics.failed,
        "invariants": [
            {"name": i.name, "value": i.value, "threshold": i.threshold, "passed": i.passed}
            for i in metrics.invariants
        ],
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
        "problems": [asdict(p) for p in metrics.problems],
        "groups": {
            "by_kind_and_language": [asdict(g) for g in metrics.by_kind_and_language],
            "by_language": [asdict(g) for g in metrics.by_language],
            "all": asdict(metrics.total),
        },
        "refusals": dict(metrics.refusals),
        "judge": asdict(metrics.judge),
        "cases": [asdict(c) for c in metrics.cases],
        "usage": usage_of(runs).as_json(),
        "owner_rating": _rating_json(rating),
    }


def _rating_json(rating: WhatIfRating | None) -> dict[str, object] | None:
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
