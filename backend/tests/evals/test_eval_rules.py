"""`just eval rules` (task 6.14): Kela's calculator cases and the seeded personas' assessments
through the rules engine, the report it writes and when it fails. No database, no model."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from raindeer.evals.__main__ import ALL, SUITES
from raindeer.evals.__main__ import main as eval_main
from raindeer.evals.rules.cases import GOLDEN_FILE
from raindeer.evals.rules.suite import SUITE_FILE


def _run(tmp_path: Path, *args: str) -> tuple[int, dict[str, Any], str]:
    code = eval_main(["rules", "--report-dir", str(tmp_path), *args])
    (json_path,) = tmp_path.glob("eval-rules-*.json")
    (markdown_path,) = tmp_path.glob("eval-rules-*.md")
    assert json_path.stem == markdown_path.stem
    report = json.loads(json_path.read_text(encoding="utf-8"))
    return code, report, markdown_path.read_text(encoding="utf-8")


def _golden_with(tmp_path: Path, benefit: str, case_id: str, field: str, amount: float) -> Path:
    data = yaml.safe_load(GOLDEN_FILE.read_text(encoding="utf-8"))
    (case,) = [c for c in data[benefit] if c["id"] == case_id]
    case["kela"][field] = amount
    path = tmp_path / "golden" / "kela.yaml"
    path.parent.mkdir()
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def test_rules_is_a_suite_of_just_eval_and_of_all() -> None:
    assert "rules" in SUITES and "rules" in ALL


def test_every_kela_case_reproduces_and_every_persona_is_as_expected(tmp_path: Path) -> None:
    code, report, markdown = _run(tmp_path)

    assert code == 0
    assert report["failed"] is False
    counts: dict[str, int] = {}
    for case in report["cases"]:
        counts[case["benefit"]] = counts.get(case["benefit"], 0) + 1
        assert case["passed"] is True, case
        # The phase criterion: within 1 EUR; they match to the cent.
        assert case["difference"] == "0.00", case
    assert counts == {"housing_allowance": 5, "yleistuki": 6, "toimeentulotuki": 3}
    assert set(report["personas"]) == {"aleksi", "jari", "mikael", "sanna", "iida"}
    assert all(p["passed"] for p in report["personas"].values())
    aleksi = report["personas"]["aleksi"]
    assert aleksi["month"] == "2026-10-01"
    assert {b["benefit"]: (b["status"], b["amount"]) for b in aleksi["benefits"]} == {
        "housing_allowance": ("paid", "412.00"),
        "yleistuki": ("paid", "800.02"),
        "toimeentulotuki": ("not_relevant", None),
    }
    # One finding per differing housing allowance row; the yleistuki decision reproduces.
    assert [
        (d["benefit"], d["month"], d["decision_amount"], d["calculated_amount"])
        for d in aleksi["calculation_differs"]
    ] == [
        ("housing_allowance", "2026-08-01", "455.00", "262.50"),
        ("housing_allowance", "2026-09-01", "412.00", "0.00"),
    ]
    assert "**The gate passes.**" in markdown
    assert "ha-2-tampere-single-letter-income" in markdown


def test_a_case_off_by_more_than_one_euro_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden = _golden_with(
        tmp_path, "housing_allowance", "ha-1-tampere-single-part-time", "amount", 86.76
    )

    code, report, markdown = _run(tmp_path, "--golden", str(golden))

    assert code == 1
    (failed,) = [c for c in report["cases"] if not c["passed"]]
    assert (failed["id"], failed["expected"], failed["computed"]) == (
        "ha-1-tampere-single-part-time",
        "86.76",
        "85.75",
    )
    assert failed["difference"] == "-1.01"
    assert "**The run fails.**" in markdown
    assert "FAIL" in capsys.readouterr().out


def test_a_case_off_by_exactly_one_euro_passes(tmp_path: Path) -> None:
    golden = _golden_with(tmp_path, "yleistuki", "yt-2-part-time-wages", "monthly", 394.67)

    code, report, _ = _run(tmp_path, "--golden", str(golden))

    assert code == 0
    (case,) = [c for c in report["cases"] if c["id"] == "yt-2-part-time-wages"]
    assert (case["passed"], case["difference"]) == (True, "-1.00")


def test_a_persona_unlike_its_expectation_fails_the_run(tmp_path: Path) -> None:
    suite = yaml.safe_load(SUITE_FILE.read_text(encoding="utf-8"))
    suite["personas"]["sanna"]["benefits"]["yleistuki"]["amount"] = "179.95"
    path = tmp_path / "suite" / "suite.yaml"
    path.parent.mkdir()
    path.write_text(yaml.safe_dump(suite, allow_unicode=True), encoding="utf-8")

    code, report, _ = _run(tmp_path, "--suite", str(path))

    assert code == 1
    assert report["personas"]["sanna"]["passed"] is False
    assert report["personas"]["sanna"]["problems"] == [
        "yleistuki: expected maybe_eligible 179.95, computed maybe_eligible 179.96"
    ]
    assert all(p["passed"] for name, p in report["personas"].items() if name != "sanna")


def test_a_malformed_suite_is_bad_usage(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "suite.yaml"
    path.write_text("version: v1\n", encoding="utf-8")

    code = eval_main(["rules", "--suite", str(path), "--report-dir", str(tmp_path / "reports")])

    assert code == 2
    assert "eval rules:" in capsys.readouterr().err
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize(
    ("benefit", "case_id", "field"),
    [
        ("housing_allowance", "ha-1-tampere-single-part-time", "amount"),
        ("yleistuki", "yt-2-part-time-wages", "daily"),
        ("yleistuki", "yt-2-part-time-wages", "monthly"),
        ("toimeentulotuki", "tt-1-tampere-single-below-norm", "amount"),
    ],
)
def test_a_golden_case_without_kelas_amount_is_bad_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], benefit: str, case_id: str, field: str
) -> None:
    data = yaml.safe_load(GOLDEN_FILE.read_text(encoding="utf-8"))
    (case,) = [c for c in data[benefit] if c["id"] == case_id]
    del case["kela"][field]
    golden = tmp_path / "kela.yaml"
    golden.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    reports = tmp_path / "reports"

    code = eval_main(["rules", "--golden", str(golden), "--report-dir", str(reports)])

    assert code == 2
    error = capsys.readouterr().err
    assert f"eval rules: {golden}: {benefit}." in error
    assert f"kela.{field}: Field required" in error
    assert not reports.exists()
