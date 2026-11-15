"""What the What if eval's runner hands its metrics (task 11.8): each case's recorded turn with
what the metrics check it against, read before the run's transaction is rolled back."""

from collections.abc import Mapping
from dataclasses import dataclass

from raindeer.agents.claims import SlotSources
from raindeer.agents.what_if import RecordedWhatIfTurn
from raindeer.engines.scenarios import ChangesResult, ScenarioResult
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.what_if.questions import WhatIfQuestion


@dataclass(frozen=True)
class WrittenEstimate:
    """What the model wrote of an estimate that code checks for the engines' coverage (L7): the
    benefit it names and the month, as written (`YYYY-MM-01`), each None when not named."""

    benefit: str | None
    month: str | None


@dataclass(frozen=True)
class CaseRun:
    case: WhatIfQuestion
    recorded: RecordedWhatIfTurn
    # An engine case's expected result, as the preview (or `run_changes`) computes it on the
    # seeded case file on the turn's day; None for the other cases.
    expected: ScenarioResult | ChangesResult | None
    # The stored decisions and deadlines the run returned, read after the turn.
    sources: SlotSources
    # The case file's rows of each kind before and after the turn: their count and a digest of
    # their content (`chat_cases.case_rows`).
    rows_before: Mapping[str, str]
    rows_after: Mapping[str, str]
    # The turn's model calls and tokens, by alias.
    usage: UsageTally
    # One per estimate the answer's structured call wrote, in order (`written.CaseTally`).
    written: tuple[WrittenEstimate, ...] = ()
