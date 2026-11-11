"""`just eval rules`: Kela's calculator cases and the seeded personas through the rules engine.

Every case of `evals/golden/rules/kela-calculators-2026-11-10.yaml` is computed with the reviewed
parameters of `corpus/parameters.yaml` and the reference tables, and each persona of the seed is
assessed on its seeding month from its case file built in memory. No model, no database, no
network. Writes `evals/reports/eval-rules-<date>.{md,json}`. Exit code: 0 when every case is
within the suite's tolerance and every persona is as expected, 1 when not, 2 on bad usage or a
missing or malformed suite or golden file.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from raindeer.domain.values import Money
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.rules.cases import GOLDEN_FILE, GoldenError, load_cases, run_case
from raindeer.evals.rules.checks import check_persona, euros
from raindeer.evals.rules.report import Outcome, RunInfo, write_report
from raindeer.evals.rules.suite import SUITE_FILE, SuiteError, load_suite
from raindeer.evals.seed import PersonaError

REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        suite = load_suite(args.suite)
        cases = load_cases(args.golden)
    except (SuiteError, GoldenError) as error:
        print(f"eval rules: {error}", file=sys.stderr)
        return 2
    started_at = datetime.now(UTC)
    tolerance = Money(cents=int(suite.thresholds.tolerance_eur * 100))
    case_runs = [run_case(case) for case in cases]
    try:
        personas = [check_persona(name, want) for name, want in suite.personas.items()]
    except PersonaError as error:
        print(f"eval rules: {error}", file=sys.stderr)
        return 2
    outcome = Outcome(cases=case_runs, personas=personas, tolerance=tolerance)
    run = RunInfo(
        started_at=started_at,
        suite_version=suite.version,
        rules_version=RULES_VERSION,
        tables_version=REFERENCE_TABLES.version,
        golden_file=_shown_path(args.golden),
        tolerance=tolerance,
    )
    markdown_path, json_path = write_report(outcome, run, args.report_dir)
    for case_run in case_runs:
        result = "pass" if case_run.within(tolerance) else "FAIL"
        computed = euros(case_run.computed) or "refused"
        print(f"{result:8} {case_run.case.id}: {euros(case_run.case.expected)} / {computed}")
    for persona in personas:
        print(f"{'pass' if persona.passed else 'FAIL':8} persona {persona.name}")
        for problem in persona.problems:
            print(f"         {problem}")
    print(
        f"\n{'FAIL' if outcome.failed else 'pass':8} Kela cases within {euros(tolerance)} EUR: "
        f"{outcome.cases_within} / {len(case_runs)}; personas as expected: "
        f"{outcome.personas_passed} / {len(personas)}"
    )
    print(f"report: {markdown_path}\n        {json_path}")
    return 1 if outcome.failed else 0


def _shown_path(path: Path) -> str:
    """Relative to the repository when it's in it: the report holds no local paths."""
    resolved = path.resolve()
    return str(resolved.relative_to(REPO_DIR)) if resolved.is_relative_to(REPO_DIR) else path.name


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just eval rules",
        description="Run the rules eval: Kela's calculator cases and the personas (task 6.14).",
    )
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    parser.add_argument("--suite", type=Path, default=SUITE_FILE, help=argparse.SUPPRESS)
    parser.add_argument("--golden", type=Path, default=GOLDEN_FILE, help=argparse.SUPPRESS)
    return parser
