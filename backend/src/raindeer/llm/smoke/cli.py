"""`just smoke-models [--record] [--alias ROLE]`: run the smoke suite, write the report.

Live against `RAINDEER_LLM_BASE_URL` by default. `--record` calls the gateway too and writes
each case's cassette under `evals/fixtures/llm/smoke/<role>/<check>.json`; with
`RAINDEER_LLM_REPLAY_MODE=replay` the suite answers from those cassettes instead (as pytest does).
Recording also writes each case's outcome to `outcomes.json` next to the cassettes, so a replay
can check it reproduces the recorded verdict, fails and errors included.
Exit code: 0 when every required check passed, 1 when one failed or errored, 2 on bad usage.
"""

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx2

from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.smoke.report import RunInfo, gateway_label, write_report
from raindeer.llm.smoke.runner import CaseResult, ClientFactory, Outcome, exit_code, run_suite
from raindeer.llm.smoke.suite import EVALS_DIR, AliasSuite, Check, load_suite
from raindeer.llm.tracing import ModelTracer

CASSETTES_DIR = EVALS_DIR / "fixtures" / "llm" / "smoke"
REPORTS_DIR = EVALS_DIR / "reports"
OUTCOMES_FILE = "outcomes.json"
_OUTCOMES_FORMAT = 1


def rerecord_hint(alias: Alias) -> str:
    return f"just smoke-models --record --alias {alias.name.lower()}"


def cassette_path(directory: Path, alias: Alias, check: Check) -> Path:
    return directory / alias.name.lower() / f"{check.value}.json"


def outcome_key(alias: Alias, check: Check) -> str:
    return f"{alias.name.lower()}/{check.value}"


def read_outcomes(cassettes_dir: Path) -> dict[str, Outcome]:
    """The outcome each case had when its cassette was recorded; empty before any recording."""
    path = cassettes_dir / OUTCOMES_FILE
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != _OUTCOMES_FORMAT:
        raise ValueError(f"{path}: unknown format {data.get('format')!r}")
    outcomes: dict[str, Outcome] = data["outcomes"]
    return outcomes


def write_outcomes(cassettes_dir: Path, results: Sequence[CaseResult]) -> Path:
    """Merge a recording run's outcomes into `outcomes.json`; a run limited to some aliases
    keeps the others' entries. Sorted, so the file is deterministic."""
    outcomes = read_outcomes(cassettes_dir)
    for result in results:
        if result.check is not None:
            outcomes[outcome_key(result.alias, result.check)] = result.outcome
    path = cassettes_dir / OUTCOMES_FILE
    data = {"format": _OUTCOMES_FORMAT, "outcomes": dict(sorted(outcomes.items()))}
    cassettes_dir.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def client_factory(
    settings: Settings,
    mode: LlmReplayMode,
    cassettes_dir: Path,
    *,
    tracer: ModelTracer,
    inner: httpx2.AsyncBaseTransport | None = None,
) -> ClientFactory:
    """A client per case on its own cassette; `inner` replaces the real HTTP transport (the
    fake gateway that writes the placeholder cassettes)."""

    def make(entry: AliasSuite, check: Check) -> LlmClient:
        transport = ReplayTransport(
            mode,
            cassette_path(cassettes_dir, entry.alias, check),
            inner=inner,
            rerecord_hint=rerecord_hint(entry.alias),
        )
        return LlmClient.from_settings(settings, transport=transport, tracer=tracer)

    return make


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    missing = [
        name
        for name, value in (
            ("RAINDEER_LLM_BASE_URL", settings.llm_base_url),
            ("RAINDEER_LLM_API_KEY", settings.llm_api_key),
        )
        if value is None
    ]
    if missing:
        print(f"smoke-models: {', '.join(missing)} not set (infra/compose/.env)", file=sys.stderr)
        return 2
    mode: LlmReplayMode = "record" if args.record else settings.llm_replay_mode
    selected = (
        None if args.alias is None else tuple(a for a in Alias if a.name.lower() in args.alias)
    )
    suite = load_suite()
    tracer = ModelTracer.from_settings(settings)
    run = RunInfo(
        started_at=datetime.now(UTC),
        suite_version=suite.version,
        mode=mode,
        gateway=gateway_label(settings.llm_base_url),
        aliases=selected,
    )
    try:
        results = asyncio.run(
            run_suite(
                suite,
                client_factory(settings, mode, args.cassettes_dir, tracer=tracer),
                aliases=selected,
                on_result=_print_result,
            )
        )
    finally:
        tracer.shutdown()
    if mode == "record":
        write_outcomes(args.cassettes_dir, results)
    markdown_path, json_path = write_report(results, run, args.report_dir)
    print(f"report: {markdown_path}\n        {json_path}")
    return exit_code(results)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just smoke-models", description="Run the model smoke suite (task 2.7)."
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="call the gateway and write each case's cassette (replaces the old ones)",
    )
    parser.add_argument(
        "--alias",
        action="append",
        choices=[alias.name.lower() for alias in Alias],
        metavar="ROLE",
        help="only this alias's cases, by role (extract, vision, ...); may be repeated",
    )
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    parser.add_argument("--cassettes-dir", type=Path, default=CASSETTES_DIR, help=argparse.SUPPRESS)
    return parser


def _print_result(result: CaseResult) -> None:
    check = "—" if result.check is None else result.check.value
    outcome = result.outcome if result.error_class is None else f"error ({result.error_class})"
    print(f"{result.alias.value:<18} {check:<18} {outcome:<8} {result.reason}", flush=True)
