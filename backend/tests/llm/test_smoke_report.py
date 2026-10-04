"""The smoke report (task 2.7): pass, fail, skip and error rows, Finnish outputs, no secrets."""

import json
from datetime import UTC, datetime
from pathlib import Path

from raindeer.llm.aliases import Alias
from raindeer.llm.smoke.report import (
    RunInfo,
    gateway_label,
    report_json,
    report_markdown,
    write_report,
)
from raindeer.llm.smoke.runner import CaseResult
from raindeer.llm.smoke.suite import Check

FINNISH_OUTPUT = "Sinulle on myönnetty asumistukea.\nVoit hakea muutosta 30 päivässä."

RESULTS = [
    CaseResult(
        alias=Alias.EXPLAIN,
        check=Check.FINNISH,
        level="required",
        outcome="pass",
        reason="9 Finnish and 0 English stopwords in 14 words",
        latency_seconds=1.234,
        attempts=1,
        retries=0,
        error_class=None,
        model="raindeer-explain",
        output=FINNISH_OUTPUT,
    ),
    CaseResult(
        alias=Alias.SMALL,
        check=Check.TOOL_CALL,
        level="informational",
        outcome="fail",
        reason="2 tool calls | expected exactly one",
        latency_seconds=0.5,
        attempts=1,
        retries=0,
        error_class=None,
        model="raindeer-small",
        output='{"appeal_days": 30}',
    ),
    CaseResult(
        alias=Alias.RERANK,
        check=None,
        level=None,
        outcome="skip",
        reason="not mapped until phase 5",
        latency_seconds=0.0,
        attempts=0,
        retries=0,
        error_class=None,
        model=None,
        output=None,
    ),
    CaseResult(
        alias=Alias.OCR,
        check=Check.OCR_IMAGE,
        level="required",
        outcome="error",
        reason="raindeer-ocr: model unavailable after 3 attempt(s): ConnectError",
        latency_seconds=3.0,
        attempts=3,
        retries=2,
        error_class="ModelUnavailableError",
        model=None,
        output=None,
    ),
]

RUN = RunInfo(
    started_at=datetime(2026, 10, 5, 9, 30, tzinfo=UTC),
    suite_version="v1",
    mode="live",
    gateway="localhost:4000",
    aliases=None,
)


def _table_rows(markdown: str) -> list[list[str]]:
    section = markdown.split("## Checks", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("| ")][2:]
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines]


def test_markdown_renders_a_row_per_case_with_its_outcome() -> None:
    markdown = report_markdown(RESULTS, RUN)
    rows = _table_rows(markdown)
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [
        ("raindeer-explain", "finnish", "required", "pass"),
        ("raindeer-small", "tool_call", "informational", "fail"),
        ("raindeer-rerank", "—", "—", "skip"),
        ("raindeer-ocr", "ocr_image", "required", "error: ModelUnavailableError"),
    ]


def test_markdown_escapes_pipes_in_reasons() -> None:
    row = _table_rows(report_markdown(RESULTS, RUN))[1]
    assert row[4] == "2 tool calls \\| expected exactly one"


def test_markdown_shows_latency_attempts_and_retries() -> None:
    row = _table_rows(report_markdown(RESULTS, RUN))[3]
    assert row[5:8] == ["3.00", "3", "2"]


def test_markdown_summarises_required_and_informational_per_alias() -> None:
    markdown = report_markdown(RESULTS, RUN)
    summary = markdown.split("## Summary", 1)[1].split("\n## ", 1)[0]
    assert "| raindeer-explain | 1/1 pass | — |" in summary
    assert "| raindeer-small | — | 0/1 pass, 1 fail |" in summary
    assert "| raindeer-ocr | 0/1 pass, 1 error |" in summary
    assert "| raindeer-rerank | skipped: not mapped until phase 5 |" in summary


def test_markdown_keeps_the_finnish_outputs_for_rating() -> None:
    markdown = report_markdown(RESULTS, RUN)
    section = markdown.split("## Finnish outputs for rating", 1)[1]
    assert "### raindeer-explain (required, pass)" in section
    assert "> Sinulle on myönnetty asumistukea.\n> Voit hakea muutosta 30 päivässä." in section


def test_markdown_header_names_the_run() -> None:
    markdown = report_markdown(RESULTS, RUN)
    assert markdown.startswith("# Model smoke report 2026-10-05\n")
    assert "TEST" in markdown.split("## Summary", 1)[0]
    assert "localhost:4000" in markdown


def test_json_holds_every_result_and_the_counts() -> None:
    data = report_json(RESULTS, RUN)
    assert json.loads(json.dumps(data)) == data
    assert data["summary"] == {
        "pass": 1,
        "fail": 1,
        "skip": 1,
        "error": 1,
        "required_not_passed": 1,
    }
    results = data["results"]
    assert isinstance(results, list)
    assert [r["outcome"] for r in results] == ["pass", "fail", "skip", "error"]
    assert results[0]["alias"] == "raindeer-explain"
    assert results[0]["output"] == FINNISH_OUTPUT
    assert results[2]["check"] is None
    assert results[3]["error_class"] == "ModelUnavailableError"
    assert data["started_at"] == "2026-10-05T12:30:00+03:00"


def test_gateway_label_keeps_host_and_port_only() -> None:
    assert gateway_label("http://user:SENTINEL-secret@localhost:4000/v1?key=SENTINEL") == (
        "localhost:4000"
    )
    assert gateway_label("https://gateway.example") == "gateway.example"
    assert gateway_label(None) is None


def test_write_report_names_the_files_by_helsinki_date_and_aliases(tmp_path: Path) -> None:
    md, js = write_report(RESULTS, RUN, tmp_path)
    assert (md.name, js.name) == ("smoke-models-2026-10-05.md", "smoke-models-2026-10-05.json")
    assert json.loads(js.read_text(encoding="utf-8"))["mode"] == "live"
    late = RunInfo(
        started_at=datetime(2026, 10, 5, 22, 30, tzinfo=UTC),
        suite_version="v1",
        mode="replay",
        gateway=None,
        aliases=(Alias.EXTRACT, Alias.OCR),
    )
    md, js = write_report(RESULTS, late, tmp_path)
    assert md.name == "smoke-models-2026-10-06-extract-ocr.md"
    assert js.name == "smoke-models-2026-10-06-extract-ocr.json"
