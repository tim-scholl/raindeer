"""The rules report: `eval-rules-<date>.md` for reading and `.json` for tools.

The run calls no model and reads no database, so there is one kind of report, committed like a
recording run's of the other suites. It holds case ids, synthetic amounts and the personas'
computed results, nothing else.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

from raindeer.domain.kinds import BenefitCode
from raindeer.domain.statuses import BenefitStatus
from raindeer.domain.values import Money
from raindeer.evals.rules.cases import CaseRun
from raindeer.evals.rules.checks import PersonaRun, euros

HELSINKI: Final = ZoneInfo("Europe/Helsinki")
REPORT_FORMAT: Final = 1
BENEFIT_ORDER: Final = (
    BenefitCode.HOUSING_ALLOWANCE,
    BenefitCode.YLEISTUKI,
    BenefitCode.TOIMEENTULOTUKI,
)


@dataclass(frozen=True)
class RunInfo:
    started_at: datetime
    suite_version: str
    rules_version: str
    tables_version: str
    golden_file: str
    tolerance: Money

    @property
    def date(self) -> date:
        return self.started_at.astimezone(HELSINKI).date()


@dataclass(frozen=True)
class Outcome:
    cases: Sequence[CaseRun]
    personas: Sequence[PersonaRun]
    tolerance: Money

    @property
    def cases_within(self) -> int:
        return sum(run.within(self.tolerance) for run in self.cases)

    @property
    def personas_passed(self) -> int:
        return sum(run.passed for run in self.personas)

    @property
    def failed(self) -> bool:
        return self.cases_within != len(self.cases) or self.personas_passed != len(self.personas)


def report_stem(run: RunInfo) -> str:
    return f"eval-rules-{run.date.isoformat()}"


def write_report(outcome: Outcome, run: RunInfo, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report_stem(run)
    markdown_path = directory / f"{stem}.md"
    json_path = directory / f"{stem}.json"
    markdown_path.write_text(report_markdown(outcome, run), encoding="utf-8")
    text = json.dumps(report_json(outcome, run), indent=2, ensure_ascii=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    return markdown_path, json_path


def _result(passed: bool) -> str:
    return "pass" if passed else "**FAIL**"


def _cell(value: str | None) -> str:
    return "-" if value is None else value


def report_markdown(outcome: Outcome, run: RunInfo) -> str:
    verdict = "**The run fails.**" if outcome.failed else "**The gate passes.**"
    cases, personas = len(outcome.cases), len(outcome.personas)
    tolerance = euros(run.tolerance)
    lines = [
        f"# Rules eval {run.date.isoformat()}",
        "",
        f"TEST: Kela's calculator cases (`{run.golden_file}`, synthetic inputs) and the five "
        "seeded personas' case files, built in memory from the golden extractions. "
        f"Suite {run.suite_version}, rules {run.rules_version}, reference tables "
        f"{run.tables_version}, started "
        f"{run.started_at.astimezone(HELSINKI).isoformat(timespec='seconds')}.",
        "",
        "No model and no database: the parameters are the reviewed rows of "
        "`corpus/parameters.yaml` (D12), the tables the generated reference modules (D19). "
        "Amounts in euros a month (yleistuki: 21,5 days, its daily amount beside it); the "
        "difference is computed minus Kela's.",
        "",
        "## Gate",
        "",
        verdict,
        "",
        "| Gate | Value | Threshold | Result |",
        "| --- | --- | --- | --- |",
        f"| Kela cases within {tolerance} EUR | {outcome.cases_within} / {cases} | all | "
        f"{_result(outcome.cases_within == cases)} |",
        f"| Personas as expected | {outcome.personas_passed} / {personas} | all | "
        f"{_result(outcome.personas_passed == personas)} |",
    ]
    lines += _case_tables(outcome)
    lines += ["", "## Personas", ""]
    lines += [
        "Each persona's assessment on its seeding month, as `just seed` stores it: status, "
        "amount and its provenance per benefit (the estimate is the month's calculation from "
        "the case file behind every status), and the decision rows compared on their first "
        "month (D13). `recompute_benefits` raises one `calculation_differs` finding per "
        "differing row and one `possible_entitlement` per `maybe_eligible` benefit.",
    ]
    for persona in outcome.personas:
        lines += _persona_section(persona)
    return "\n".join(lines) + "\n"


def _case_tables(outcome: Outcome) -> list[str]:
    lines: list[str] = []
    for code in BENEFIT_ORDER:
        runs = [run for run in outcome.cases if run.case.benefit is code]
        if not runs:
            continue
        daily = code is BenefitCode.YLEISTUKI
        lines += ["", f"## Kela cases, {code.value}", ""]
        header = "| Case | Month | Kela | Computed | Difference |"
        if daily:
            header += " Kela a day | Computed a day |"
        lines += [header + " Result |", "| --- " * (7 if daily else 5) + "| --- |"]
        for run in runs:
            row = (
                f"| {run.case.id} | {run.case.month.isoformat()[:7]} | "
                f"{euros(run.case.expected)} | {_cell(euros(run.computed))} | "
                f"{_cell(euros(run.difference))} |"
            )
            if daily:
                row += f" {_cell(euros(run.case.expected_daily))} | "
                row += f"{_cell(euros(run.computed_daily))} |"
            reason = "" if run.result.reason is None else f" ({run.result.reason.value})"
            lines.append(f"{row} {_result(run.within(outcome.tolerance))}{reason} |")
    return lines


def _persona_section(persona: PersonaRun) -> list[str]:
    assessment = persona.assessment
    lines = [
        "",
        f"### {persona.name}, {assessment.month.isoformat()[:7]}: {_result(persona.passed)}",
        "",
        "| Benefit | Status | Amount | Provenance | Estimate | Missing |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in sorted(assessment.benefits, key=lambda b: BENEFIT_ORDER.index(b.benefit)):
        provenance = None if item.provenance is None else item.provenance.value
        lines.append(
            f"| {item.benefit.value} | {item.status.value} | {_cell(euros(item.amount))} | "
            f"{_cell(provenance)} | {_cell(euros(item.estimate))} | "
            f"{', '.join(item.missing) or '-'} |"
        )
    if assessment.reproductions:
        lines += [
            "",
            "| Decision row | First month | Decision | Calculated | Differs |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in sorted(assessment.reproductions, key=lambda r: (r.month, r.benefit.value)):
            per = " a day" if row.per_day else ""
            lines.append(
                f"| {row.benefit.value} | {row.month.isoformat()[:7]} | "
                f"{euros(row.decision_amount)}{per} | "
                f"{_cell(euros(row.calculated_amount))}{per} | "
                f"{'yes' if row.differs else 'no'} |"
            )
    else:
        lines += ["", "No decision row compared."]
    maybe = [
        i.benefit.value for i in assessment.benefits if i.status is BenefitStatus.MAYBE_ELIGIBLE
    ]
    lines += [
        "",
        f"Findings expected: `calculation_differs` {len(persona.calculation_differs)}, "
        f"`possible_entitlement` {len(maybe)}" + (f" ({', '.join(maybe)})." if maybe else "."),
    ]
    if persona.problems:
        lines += ["", "Not as expected:", "", *(f"- {problem}" for problem in persona.problems)]
    return lines


def report_json(outcome: Outcome, run: RunInfo) -> dict[str, object]:
    return {
        "format": REPORT_FORMAT,
        "date": run.date.isoformat(),
        "started_at": run.started_at.isoformat(),
        "suite_version": run.suite_version,
        "rules_version": run.rules_version,
        "tables_version": run.tables_version,
        "golden_file": run.golden_file,
        "tolerance": euros(run.tolerance),
        "failed": outcome.failed,
        "gate": {
            "cases_within": outcome.cases_within,
            "cases": len(outcome.cases),
            "personas_passed": outcome.personas_passed,
            "personas": len(outcome.personas),
        },
        "cases": [
            {
                "id": case_run.case.id,
                "benefit": case_run.case.benefit.value,
                "month": case_run.case.month.isoformat(),
                "expected": euros(case_run.case.expected),
                "computed": euros(case_run.computed),
                "difference": euros(case_run.difference),
                "expected_daily": euros(case_run.case.expected_daily),
                "computed_daily": euros(case_run.computed_daily),
                "reason": None if case_run.result.reason is None else case_run.result.reason.value,
                "passed": case_run.within(outcome.tolerance),
            }
            for case_run in outcome.cases
        ],
        "personas": {persona.name: _persona_json(persona) for persona in outcome.personas},
    }


def _persona_json(persona: PersonaRun) -> dict[str, object]:
    assessment = persona.assessment
    return {
        "month": assessment.month.isoformat(),
        "passed": persona.passed,
        "problems": list(persona.problems),
        "benefits": [
            {
                "benefit": item.benefit.value,
                "status": item.status.value,
                "amount": euros(item.amount),
                "provenance": None if item.provenance is None else item.provenance.value,
                "estimate": euros(item.estimate),
                "missing": list(item.missing),
            }
            for item in sorted(assessment.benefits, key=lambda b: BENEFIT_ORDER.index(b.benefit))
        ],
        "reproductions": [
            {
                "benefit": row.benefit.value,
                "month": row.month.isoformat(),
                "per_day": row.per_day,
                "decision_amount": euros(row.decision_amount),
                "calculated_amount": euros(row.calculated_amount),
                "differs": row.differs,
            }
            for row in sorted(assessment.reproductions, key=lambda r: (r.month, r.benefit.value))
        ],
        "calculation_differs": [
            {
                "benefit": row.benefit.value,
                "month": row.month.isoformat(),
                "decision_amount": euros(row.decision_amount),
                "calculated_amount": euros(row.calculated_amount),
            }
            for row in persona.calculation_differs
        ],
        "possible_entitlement": [
            item.benefit.value
            for item in assessment.benefits
            if item.status is BenefitStatus.MAYBE_ELIGIBLE
        ],
    }
