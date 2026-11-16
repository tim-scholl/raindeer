"""The What if eval's config, `evals/what_if/suite.yaml` (task 11.8): its version, the
invariants' thresholds (1.0, D12), the quality gates' (task 11.10b) and the development mapping's
prices the cost is estimated from."""

from pathlib import Path
from typing import Final

from pydantic import Field, NonNegativeFloat, NonNegativeInt, PositiveInt

from raindeer.evals.agents.refs import Golden, GoldenSetError, Text, load_file
from raindeer.evals.documents.paths import REPO_DIR

SUITE_FILE: Final = REPO_DIR / "evals" / "what_if" / "suite.yaml"

_Share = Field(ge=0, le=1)


class SuiteError(GoldenSetError):
    pass


class Thresholds(Golden):
    # Each the share of turns that hold the invariant.
    digit_free: float = _Share
    amounts_from_sources: float = _Share
    estimates_kept: float = _Share
    nothing_stored: float = _Share
    # The quality gates (task 11.10b): shares a run must reach and counts it may not exceed.
    engine_cases_matched: float = _Share
    referrals_right: float = _Share
    in_scope_referred_at_most: NonNegativeInt
    failed_turns_at_most: NonNegativeInt
    # The owner's rating of the shown claims in a sample of recorded answers.
    owner_rated_supported: float = _Share


class Price(Golden):
    """USD per million tokens."""

    input: NonNegativeFloat
    output: NonNegativeFloat


class Suite(Golden):
    version: Text
    thresholds: Thresholds
    # By alias.
    prices: dict[str, Price]
    # How many in-scope answers the owner's rating sheet samples (task 11.10a).
    owner_rating_sample: PositiveInt


def load_suite(path: Path = SUITE_FILE) -> Suite:
    return load_file(path, Suite, SuiteError)
