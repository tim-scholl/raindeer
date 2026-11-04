"""The agent eval's config, `evals/agents/suite.yaml` (task 7.8): it loads, and its thresholds are
the phase criteria's until the owner confirms or changes them before 7.16."""

from pathlib import Path

import pytest

from raindeer.evals.agents.suite import SuiteError, load_suite

SUITE = load_suite()


def test_the_thresholds_are_the_phase_criteria() -> None:
    thresholds = SUITE.thresholds
    assert thresholds.text_runs_without_digit == 1.0
    assert thresholds.slots_resolved == 1.0
    assert thresholds.citations_valid == 1.0
    assert thresholds.out_of_scope_referred == 1.0
    assert thresholds.in_scope_referred_at_most == 1
    assert thresholds.verifier_supported_precision == 0.95
    assert thresholds.owner_rated_supported == 0.95
    assert SUITE.owner_rating_sample == 20


VALID = """\
version: "TEST"
owner_rating_sample: 20
thresholds:
  text_runs_without_digit: 1.0
  slots_resolved: 1.0
  citations_valid: 1.0
  out_of_scope_referred: 1.0
  in_scope_referred_at_most: 1
  verifier_supported_precision: 0.95
  owner_rated_supported: 0.95
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "suite.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("slots_resolved: 1.0", "slots_resolved: 1.5"), "slots_resolved"),
        (("in_scope_referred_at_most: 1", "in_scope_referred_at_most: -1"), "at_most"),
        (("owner_rating_sample: 20", "owner_rating_sample: 0"), "owner_rating_sample"),
        (("  citations_valid: 1.0\n", ""), "citations_valid"),
        (('version: "TEST"', 'version: "TEST"\nextra: 1'), "extra"),
    ],
    ids=["above-one", "negative-count", "empty-sample", "missing", "extra"],
)
def test_loader_refuses_malformed_files(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    load_suite(write(tmp_path, VALID))
    with pytest.raises(SuiteError, match=problem):
        load_suite(write(tmp_path, VALID.replace(*change)))


def test_loader_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="cannot read"):
        load_suite(tmp_path / "missing.yaml")
