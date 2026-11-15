"""What a recorded What if eval run keeps for its replay to reproduce (task 11.8), as the agent
eval's `outcomes.json` does: per case, the turn as 11.6's `outcome_data` records it (the answer's
kind, its tool calls, each claim's and estimate's fate, the simulations' inputs and the amounts of
the estimates shown), the calls and tokens per alias, and the `benefit` and `month` each written
estimate named (`written.py`). No sentence of an answer; no ids, which
differ between a recording and its replay.
"""

import json
from pathlib import Path
from typing import Any, Final

from raindeer.evals.what_if.chat_cases import outcome_data
from raindeer.evals.what_if.runs import CaseRun

OUTCOMES_FORMAT: Final = 1

type Outcomes = dict[str, Any]


def case_outcome(run: CaseRun) -> dict[str, Any]:
    written = [{"benefit": w.benefit, "month": w.month} for w in run.written]
    return {"turn": outcome_data(run.recorded), "usage": run.usage.as_json(), "written": written}


def outcomes_of(runs: list[CaseRun]) -> Outcomes:
    return {"format": OUTCOMES_FORMAT, "cases": {run.case.id: case_outcome(run) for run in runs}}


def with_case(outcomes: Outcomes | None, run: CaseRun) -> Outcomes:
    """`outcomes` with the case's recorded anew: a recording writes each case as it ends, so a
    stopped run keeps the cases before it."""
    cases = dict((outcomes or {}).get("cases", {}))
    cases[run.case.id] = case_outcome(run)
    return {"format": OUTCOMES_FORMAT, "cases": dict(sorted(cases.items()))}


def differing(recorded: Outcomes, replayed: Outcomes) -> list[str]:
    """The cases whose outcomes differ, or that only one of them holds, sorted."""
    before: dict[str, Any] = recorded.get("cases", {})
    after: dict[str, Any] = replayed.get("cases", {})
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def read_outcomes(path: Path) -> Outcomes | None:
    if not path.is_file():
        return None
    found: Outcomes = json.loads(path.read_text(encoding="utf-8"))
    return found


def write_outcomes(path: Path, outcomes: Outcomes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(outcomes, indent=2, ensure_ascii=False, sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8")
