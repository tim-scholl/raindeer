"""The outcomes a recording run had, which a replay must reproduce (task 5.13b, as the extraction
eval's 2.7 decision).

`evals/fixtures/llm/retrieval/outcomes.json`, next to the query cassette: per question the rank of
its first accepted wording and of each accepted section at every stage, and whether it was
reranked. Ranks and labels only, never section version ids: those are new on every ingest.
"""

import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

from raindeer.evals.retrieval.scoring import QuestionRun, Stage

_FORMAT: Final = 1

Outcome = dict[str, Any]


def outcome_of(run: QuestionRun) -> Outcome:
    return {
        "ranks": {stage.value: run.rank(stage) for stage in Stage},
        "accepted": accepted_ranks(run),
        "reranked": run.reranked,
    }


def accepted_ranks(run: QuestionRun) -> dict[str, dict[str, int | None]]:
    """Each accepted section's rank at every stage, by its label."""
    by_stage = {stage: run.accepted_ranks(stage) for stage in Stage}
    return {
        label: {stage.value: ranks[label] for stage, ranks in by_stage.items()}
        for label in by_stage[Stage.RERANKED]
    }


def outcomes_of(runs: Iterable[QuestionRun]) -> dict[str, Outcome]:
    return {run.question_id: outcome_of(run) for run in runs}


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
    """Replace the file with a recording run's outcomes (the run always asks every question).
    Sorted, so a re-recording diffs only where an outcome changed."""
    data = {"format": _FORMAT, "outcomes": dict(sorted(outcomes.items()))}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def differing(replayed: dict[str, Outcome], recorded: dict[str, Outcome]) -> list[str]:
    """The questions whose outcome changed, appeared or went missing, sorted."""
    return sorted(
        key for key in replayed.keys() | recorded.keys() if replayed.get(key) != recorded.get(key)
    )
