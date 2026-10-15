"""The extraction eval's config (task 3.14)."""

from pathlib import Path

import pytest

from raindeer.evals.extraction.suite import SuiteError, load_suite


def test_the_committed_suite_has_the_confirmed_thresholds() -> None:
    suite = load_suite()

    # Confirmed by the owner on 2026-10-07 (docs/tasks/phase-3.md, phase criteria).
    assert suite.thresholds.classification_accuracy == 0.95
    assert suite.thresholds.critical_accuracy_pdf == 0.95
    assert suite.thresholds.critical_accuracy_scan == 0.90
    assert suite.thresholds.wrong_critical == 0


def test_a_malformed_suite_names_the_field(tmp_path: Path) -> None:
    path = tmp_path / "suite.yaml"
    path.write_text(
        "version: v1\nthresholds:\n  classification_accuracy: 1.5\n"
        "  critical_accuracy_pdf: 0.95\n  critical_accuracy_scan: 0.9\n  wrong_critical: 0\n",
        encoding="utf-8",
    )

    with pytest.raises(SuiteError, match=r"thresholds\.classification_accuracy"):
        load_suite(path)


def test_a_missing_suite_is_a_suite_error(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="cannot read"):
        load_suite(tmp_path / "absent.yaml")
