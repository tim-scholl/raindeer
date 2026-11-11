"""The extraction report, its file names and the eval's command line (task 3.14)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from raindeer.evals.__main__ import main as eval_main
from raindeer.evals.extraction.cli import _paths
from raindeer.evals.extraction.cli import main as extraction_main
from raindeer.evals.extraction.metrics import Metrics, compute
from raindeer.evals.extraction.report import (
    EvalMode,
    RunInfo,
    report_json,
    report_markdown,
    report_stem,
)
from raindeer.evals.extraction.runner import (
    EVAL_PATHS,
    EvalPath,
    ExtractionRecord,
    Records,
    renderings,
)
from raindeer.evals.extraction.scoring import FieldOutcome, FieldResult
from raindeer.evals.extraction.suite import load_suite

CASES = {case.name: case for case in renderings()}
# 23:30 UTC is the next day in Helsinki.
STARTED = datetime(2026, 10, 15, 23, 30, tzinfo=UTC)


def _run(
    mode: EvalMode = "record",
    documents: tuple[str, ...] | None = None,
    paths: tuple[EvalPath, ...] = EVAL_PATHS,
) -> RunInfo:
    return RunInfo(STARTED, "v1", mode, "localhost:4000", documents, paths, ("classify/v2",))


def _metrics(*, wrong: bool = False) -> Metrics:
    case = CASES["aleksi-yleistuki.scan"]
    got = "2026|05|09" if wrong else "2026-05-08"
    result = FieldResult.WRONG if wrong else FieldResult.OK
    outcome = FieldOutcome("decision_date", result, True, "2026-05-08", got)
    records = Records(extractions=[ExtractionRecord(case, "ocr_hosted", (outcome,), None, 1, None)])
    return compute(
        records, load_suite().thresholds, "ocr_hosted", timed=False, with_redaction=False
    )


@pytest.mark.parametrize(
    ("run", "stem"),
    [
        (_run(), "eval-extraction-2026-10-16"),
        (_run(documents=("aleksi-yleistuki",)), "eval-extraction-2026-10-16.partial.local"),
        (_run(paths=("text_layer",)), "eval-extraction-2026-10-16.partial.local"),
        (_run("replay"), "eval-extraction-2026-10-16.replay.local"),
        (_run("live"), "eval-extraction-2026-10-16.live.local"),
    ],
)
def test_only_a_full_recording_writes_the_baseline_name(run: RunInfo, stem: str) -> None:
    assert report_stem(run) == stem


def test_the_local_reports_are_ignored_by_git() -> None:
    gitignore = (Path(__file__).resolve().parents[3] / ".gitignore").read_text(encoding="utf-8")

    assert "evals/reports/*.local.*" in gitignore.splitlines()


def test_a_failing_gate_shows_in_both_files() -> None:
    metrics = _metrics(wrong=True)

    markdown = report_markdown(metrics, _run())
    data = report_json(metrics, _run())

    assert "**A gate fails.**" in markdown
    assert (
        "| Critical fields proposed wrong (text_layer and ocr_hosted) | 1 | ≤ 0 | **FAIL** |"
        in (markdown)
    )
    assert data["passed"] is False
    # Pipes in a value don't break the table.
    assert "`2026\\|05\\|09`" in markdown


def test_the_json_names_the_run_and_holds_no_secret() -> None:
    data = report_json(_metrics(), _run())

    assert data["date"] == "2026-10-16"
    assert data["gateway"] == "localhost:4000"
    assert data["default_path"] == "ocr_hosted"
    assert data["passed"] is True
    assert data["latency_seconds"] is None
    text = json.dumps(data)
    assert "http" not in text
    assert "sk-" not in text


def test_a_replay_says_latency_was_not_measured() -> None:
    assert "Not measured: a replay answers from the cassettes." in report_markdown(
        _metrics(), _run("replay")
    )


def test_vision_grounded_on_vision_text_brings_its_answer_along() -> None:
    assert _paths(["vision_vision"]) == ("vision_hosted", "vision_vision")
    assert _paths(None) == EVAL_PATHS


def test_an_unknown_suite_is_bad_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert eval_main(["no-such-suite"]) == 2
    assert "unknown suite" in capsys.readouterr().err


def test_a_replay_of_one_document_writes_a_local_report(tmp_path: Path) -> None:
    # A document right on every path (the dental invoice's date is flagged for review since the
    # hosted mapping's recording, task 7.5), so the run passes its gates.
    document = "aleksi-housing-allowance-revised"
    code = extraction_main(["--document", document, "--report-dir", str(tmp_path)])

    assert code == 0
    reports = sorted(path.name for path in tmp_path.iterdir())
    assert len(reports) == 2
    assert all(".replay.local." in name for name in reports)
    data = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert data["documents"] == [document]
    assert set(data["paths_summary"]) == set(EVAL_PATHS)


def test_a_failing_gate_exits_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    strict = load_suite().model_copy(
        update={
            "thresholds": load_suite().thresholds.model_copy(update={"critical_accuracy_pdf": 1.0})
        }
    )
    monkeypatch.setattr("raindeer.evals.extraction.cli.load_suite", lambda: strict)

    # The misprinted payslip's sums need review: below 1.0 on the PDF.
    args = ["--document", "jari-payslip-misprint", "--path", "text_layer"]
    code = extraction_main([*args, "--report-dir", str(tmp_path)])

    assert code == 1
    data = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert data["passed"] is False
