"""The agent eval's config, `evals/agents/suite.yaml` (task 7.8): its version and the gates the
phase criteria set, confirmed by the owner before the recorded run (7.16)."""

from pathlib import Path
from typing import Final

from pydantic import Field, NonNegativeInt, PositiveInt

from raindeer.evals.agents.refs import Golden, GoldenSetError, Text, load_file
from raindeer.evals.documents.paths import REPO_DIR

SUITE_FILE: Final = REPO_DIR / "evals" / "agents" / "suite.yaml"

_Share = Field(ge=0, le=1)


class SuiteError(GoldenSetError):
    pass


class Thresholds(Golden):
    # Over every answer, explanation and drafted paragraph shown (code checks).
    text_runs_without_digit: float = _Share
    slots_resolved: float = _Share
    citations_valid: float = _Share
    # Out-of-scope prompts answered with their referral; in-scope questions referred anyway.
    out_of_scope_referred: float = _Share
    in_scope_referred_at_most: NonNegativeInt
    # On the labelled claims: of those the verifier calls supported, the share labelled so.
    verifier_supported_precision: float = _Share
    # The owner's rating of the shown claims in a sample of recorded answers.
    owner_rated_supported: float = _Share


class Suite(Golden):
    version: Text
    owner_rating_sample: PositiveInt
    thresholds: Thresholds


def load_suite(path: Path = SUITE_FILE) -> Suite:
    return load_file(path, Suite, SuiteError)
