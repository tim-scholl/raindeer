"""`just eval extraction [--record | --live] [--document ID] [--path PATH]`: run, score, report.

- default, replay: answers from the cassettes under evals/fixtures/llm/intake/, on any machine;
- `--record`: calls the gateway (the owner's machine), rewrites the cassettes it runs and merges
  its outcomes into `outcomes.json`, which a replay must reproduce (tests/evals);
- `--live`: calls the gateway but records into a temporary directory, for prompt iteration;
  nothing under evals/fixtures changes.

Writes `evals/reports/eval-extraction-<date>…` (`report.report_stem`). Exit code: 0 when every
gate the run covered passes, 1 when one fails, 2 on bad usage or missing settings.
"""

import argparse
import asyncio
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import SecretStr

from raindeer.config import Settings, get_settings
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.extraction.metrics import Metrics, compute
from raindeer.evals.extraction.outcomes import outcomes_of, read_outcomes, write_outcomes
from raindeer.evals.extraction.report import PATH_LABELS, EvalMode, RunInfo, write_report
from raindeer.evals.extraction.runner import (
    EVAL_PATHS,
    Cassettes,
    ClassificationRecord,
    EvalPath,
    ExtractionRecord,
    Record,
    Records,
    TextRecord,
    default_scan_path,
    renderings,
    run_eval,
)
from raindeer.evals.extraction.scoring import FieldResult
from raindeer.evals.extraction.suite import SuiteError, load_suite
from raindeer.evals.text_path import PdfCase
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.smoke.report import gateway_label

REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    mode: EvalMode = "record" if args.record else "live" if args.live else "replay"
    try:
        suite = load_suite()
    except SuiteError as error:
        print(f"eval extraction: {error}", file=sys.stderr)
        return 2
    settings = _settings(mode)
    if settings is None:
        print("eval extraction: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    cases = renderings()
    if args.document is not None:
        cases = [case for case in cases if case.golden.id in args.document]
        if not cases:
            print("eval extraction: no golden document with that id", file=sys.stderr)
            return 2
    paths = _paths(args.path)
    started_at = datetime.now(UTC)
    reproduced = True
    if mode == "live":
        with tempfile.TemporaryDirectory(prefix="eval-extraction-") as directory:
            records = _run(settings, "record", cases, paths, Cassettes(Path(directory)))
    else:
        records = _run(
            settings, "record" if mode == "record" else "replay", cases, paths, Cassettes()
        )
    recorded = outcomes_of([*records.classifications, *records.extractions])
    if mode == "record":
        write_outcomes(Cassettes().outcomes_file, recorded)
    elif mode == "replay" and not _reproduced(recorded):
        reproduced = False
    metrics = compute(records, suite.thresholds, default_scan_path(), timed=mode != "replay")
    run = RunInfo(
        started_at=started_at,
        suite_version=suite.version,
        mode=mode,
        gateway=None if mode == "replay" else gateway_label(settings.llm_base_url),
        documents=None if args.document is None else tuple(sorted(set(args.document))),
        paths=paths,
        prompts=_prompts(records),
    )
    markdown_path, json_path = write_report(metrics, run, args.report_dir)
    _print_summary(metrics)
    print(f"report: {markdown_path}\n        {json_path}")
    return 1 if metrics.failed or not reproduced else 0


def _settings(mode: EvalMode) -> Settings | None:
    if mode == "replay":
        # A replay needs no gateway and no database: placeholders, so it runs without a `.env`.
        # External aliases as recorded: another set would redact the requests differently. The
        # golden documents are synthetic, so the vision paths may send their page images.
        return Settings(
            database_url=SecretStr("postgresql://replay.invalid/unused"),
            llm_base_url="http://gateway.replay.invalid",
            llm_api_key=SecretStr("replay-only-not-a-key"),
            llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
            synthetic_data_only=True,
        )
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        return None
    return settings


def _paths(chosen: Sequence[str] | None) -> tuple[EvalPath, ...]:
    if chosen is None:
        return EVAL_PATHS
    selected = set(chosen)
    # `vision_vision` grounds `vision_hosted`'s answer: it needs that answer recorded first.
    if "vision_vision" in selected:
        selected.add("vision_hosted")
    return tuple(path for path in EVAL_PATHS if path in selected)


def _run(
    settings: Settings,
    mode: Literal["replay", "record"],
    cases: Sequence[PdfCase],
    paths: tuple[EvalPath, ...],
    cassettes: Cassettes,
) -> Records:
    return asyncio.run(
        run_eval(settings, mode, cases, paths, cassettes=cassettes, on_record=_print_record)
    )


def _reproduced(replayed: dict[str, dict[str, object]]) -> bool:
    """False when the replay's outcomes differ from the recording's: the code that calls or
    scores the models changed what the recording measured."""
    recorded = read_outcomes(Cassettes().outcomes_file)
    if not recorded:
        print("eval extraction: no recorded outcomes yet (just eval extraction --record)")
        return True
    differing = sorted(key for key, outcome in replayed.items() if recorded.get(key) != outcome)
    if differing:
        print(
            f"eval extraction: {len(differing)} outcome(s) differ from the recording, e.g. "
            + ", ".join(differing[:5]),
            file=sys.stderr,
        )
    return not differing


def _prompts(records: Records) -> tuple[str, ...]:
    names = {
        f"{r.result.prompt_name}/{r.result.prompt_version}"
        for r in records.classifications
        if r.result is not None
    }
    names |= {r.prompt for r in records.extractions if r.prompt is not None}
    return tuple(sorted(names))


def _print_record(record: Record) -> None:
    if isinstance(record, TextRecord):
        if record.source == "text_layer":
            return
        detail = record.error or f"{len(record.pages or ())} pages"
        line = f"ocr      {record.source:13} {record.case.name:45} {detail}"
    elif isinstance(record, ClassificationRecord):
        verdict = "ok  " if record.correct else "FAIL"
        got = record.error or (
            f"{record.result.document_type or 'other'}{' draft' if record.result.draft else ''}"
            if record.result
            else "-"
        )
        line = f"classify {record.source:13} {record.case.name:45} {verdict} {got}"
    else:
        line = _extraction_line(record)
    print(f"{line}  {record.seconds:5.1f}s", flush=True)


def _extraction_line(record: ExtractionRecord) -> str:
    tally = {result: 0 for result in FieldResult}
    for outcome in record.outcomes:
        tally[outcome.result] += 1
    critical_wrong = sum(o.critical and o.result is FieldResult.WRONG for o in record.outcomes)
    counts = "  ".join(f"{result.value} {count:3}" for result, count in tally.items())
    error = f"  {record.error}" if record.error else ""
    return (
        f"extract  {record.path:13} {record.case.name:45} {counts}  critical wrong "
        f"{critical_wrong}{error}"
    )


def _print_summary(metrics: Metrics) -> None:
    print()
    for gate in metrics.gates:
        result = {True: "pass", False: "FAIL", None: "not run"}[gate.passed]
        print(f"{result:8} {gate.label}: {gate.value} (threshold {gate.threshold})")
    for path, summary in metrics.paths.items():
        critical = summary.counts.critical
        print(
            f"{PATH_LABELS[path]:46} critical {critical.correct}/{critical.total}, "
            f"wrong {critical.wrong}"
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just eval extraction", description="Run the extraction eval (task 3.14)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--record",
        action="store_true",
        help="call the gateway, rewrite the cassettes and the recorded outcomes",
    )
    mode.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    parser.add_argument(
        "--document", action="append", help="golden document id (repeatable); default: all"
    )
    parser.add_argument(
        "--path", action="append", choices=EVAL_PATHS, help="(repeatable) default: all"
    )
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    return parser
