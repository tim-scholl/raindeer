"""The retrieval report: `eval-retrieval-<date>.md` for reading and `.json` for tools.

A recording run writes the committed report, `eval-retrieval-<date>.{md,json}`; replay and live
runs write `.replay.local` or `.live.local` files, which git ignores, as the extraction eval does.
The report holds question ids and ranks, never the gateway's key or full URL.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Final, Literal
from zoneinfo import ZoneInfo

from raindeer.corpus.search import FTS_CANDIDATES, RERANK_CANDIDATES, VECTOR_CANDIDATES
from raindeer.evals.retrieval.outcomes import accepted_ranks
from raindeer.evals.retrieval.scoring import GATE_AT, RECALL_AT, Metrics, QuestionRun, Stage

HELSINKI: Final = ZoneInfo("Europe/Helsinki")
REPORT_FORMAT: Final = 1
EvalMode = Literal["replay", "record", "live"]


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    questions_version: str
    mode: EvalMode
    # Host and port only (`smoke.report.gateway_label`); None in replay.
    gateway: str | None

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()


def report_stem(run: RunInfo) -> str:
    stem = f"eval-retrieval-{run.date.isoformat()}"
    return stem if run.mode == "record" else f"{stem}.{run.mode}.local"


def write_report(
    metrics: Metrics, runs: Sequence[QuestionRun], run: RunInfo, directory: Path
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(metrics, runs, run), encoding="utf-8")
    text = json.dumps(report_json(metrics, runs, run), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


def report_markdown(metrics: Metrics, runs: Sequence[QuestionRun], run: RunInfo) -> str:
    gate = metrics.gate
    result = {True: "pass", False: "**FAIL**", None: "not run"}[gate.passed]
    verdict = "**The run fails.**" if metrics.failed else "**The gate passes.**"
    value = "-" if gate.value is None else f"{gate.value:.3f}"
    lines = [
        f"# Retrieval eval {run.date.isoformat()}",
        "",
        "TEST: synthetic questions over the recorded Finlex fixtures. "
        f"Suite {run.suite_version}, questions {run.questions_version}, mode {run.mode}, "
        f"gateway {run.gateway or 'none'}, started "
        f"{run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}.",
        "",
        "A hit is the wording of an accepted section in force on the question's `as_of`. "
        "Recall@n: the share of questions with a hit in the top n; MRR over each stage's whole "
        "list, a miss counting 0. The reranked stage is the rerank window in served order.",
        "",
        "## Gate",
        "",
        verdict,
        "",
        "| Gate | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
        f"| {gate.label} | {value} | ≥ {gate.threshold} | {result} |",
        "",
        "## Reranked",
        "",
    ]
    if metrics.unreranked:
        lines.append(
            "**Not reranked** (each one fails the run): " + ", ".join(metrics.unreranked) + "."
        )
    else:
        lines.append("Every question was reranked.")
    for language, stages in metrics.scores.items():
        lines += ["", f"## Stages, {language.value}", ""]
        header = " | ".join(f"recall@{n}" for n in RECALL_AT)
        lines += [f"| Stage | Questions | {header} | MRR |", "| --- " * (3 + len(RECALL_AT)) + "|"]
        for stage, score in stages.items():
            recall = " | ".join(f"{score.recall[n]:.3f}" for n in RECALL_AT)
            lines.append(f"| {stage.value} | {score.questions} | {recall} | {score.mrr:.3f} |")
    lines += [
        "",
        "## Questions",
        "",
        "Rank of the first accepted wording at each stage; `-` where the stage missed it.",
        "",
        "| Question | " + " | ".join(stage.value for stage in Stage) + " | Reranked |",
        "| --- " * (2 + len(Stage)) + "|",
    ]
    for question in runs:
        ranks = " | ".join(_rank(question.rank(stage)) for stage in Stage)
        lines.append(
            f"| {question.question_id} | {ranks} | {'yes' if question.reranked else '**no**'} |"
        )
    return "\n".join([*lines, *_misses(runs)]) + "\n"


def _misses(runs: Sequence[QuestionRun]) -> list[str]:
    misses = [run for run in runs if not _in_top(run.rank(Stage.RERANKED))]
    lines = ["", "## Misses", ""]
    if not misses:
        return [*lines, f"Every question has an accepted wording in the reranked top {GATE_AT}."]
    lines += [
        f"Questions without an accepted wording in the reranked top {GATE_AT}: each accepted "
        "section's rank at every stage; `-` where the stage missed it (FTS keeps its top "
        f"{FTS_CANDIDATES}, vector its top {VECTOR_CANDIDATES}, the reranked stage the rerank "
        f"window of {RERANK_CANDIDATES}).",
        "",
        "| Question | Section | " + " | ".join(stage.value for stage in Stage) + " |",
        "| --- " * (2 + len(Stage)) + "|",
    ]
    for run in misses:
        for label, ranks in accepted_ranks(run).items():
            cells = " | ".join(_rank(ranks[stage.value]) for stage in Stage)
            lines.append(f"| {run.question_id} | {label} | {cells} |")
    return lines


def _in_top(rank: int | None) -> bool:
    return rank is not None and rank <= GATE_AT


def report_json(metrics: Metrics, runs: Sequence[QuestionRun], run: RunInfo) -> dict[str, object]:
    return {
        "format": REPORT_FORMAT,
        "date": run.date.isoformat(),
        "started_at": run.started_at.isoformat(),
        "suite_version": run.suite_version,
        "questions_version": run.questions_version,
        "mode": run.mode,
        "gateway": run.gateway,
        "failed": metrics.failed,
        "gate": {
            "label": metrics.gate.label,
            "value": metrics.gate.value,
            "threshold": metrics.gate.threshold,
            "passed": metrics.gate.passed,
        },
        "unreranked": list(metrics.unreranked),
        "stages": {
            language.value: {
                stage.value: {
                    "questions": score.questions,
                    "recall": {str(n): score.recall[n] for n in RECALL_AT},
                    "mrr": score.mrr,
                }
                for stage, score in stages.items()
            }
            for language, stages in metrics.scores.items()
        },
        "questions": [
            {
                "id": question.question_id,
                "language": question.language.value,
                "ranks": {stage.value: question.rank(stage) for stage in Stage},
                "accepted": accepted_ranks(question),
                "reranked": question.reranked,
            }
            for question in runs
        ],
    }


def _rank(rank: int | None) -> str:
    return "-" if rank is None else str(rank)
