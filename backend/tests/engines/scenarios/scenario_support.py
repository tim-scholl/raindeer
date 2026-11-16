"""Test support for `engines.scenarios` (task 6.10): the baseline households of
`cases/scenarios.yaml`, built in memory from case-file objects, and a runner. TEST values,
synthetic households.

The case-file builders and the parameters come from the rules' test support
(`tests/engines/rules`), which pytest puts on the path only for tests collected there; this
module adds it so the scenario tests also run on their own.
"""

import sys
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rules"))

from case_support import case, cents, decision, fact, household, other_income, wages
from rules_support import served_parameters

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import ScenarioSpec
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.inputs import InputValue
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import Baseline, ScenarioResult, baseline_from_case, run
from raindeer.scenarios.catalog import load_scenario_specs

SPECS: Mapping[ScenarioType, ScenarioSpec] = load_scenario_specs()
NOVEMBER = date(2026, 11, 1)

__all__ = [
    "NOVEMBER",
    "SPECS",
    "aleksi_like",
    "baseline",
    "baseline_of",
    "cents",
    "full_time_worker",
    "run_on",
    "served_parameters",
]


def _payslip_rate() -> InputValue[Decimal]:
    """Aleksi's September payslip: withholding tax 150,31 of gross 812,50 (D11)."""
    return InputValue[Decimal](
        value=Decimal(15031) / Decimal(81250),
        provenance=ProvenanceKind.DOCUMENT,
        sources=(ObjectRef(type=ObjectType.EXTRACTION, id=new_id()),),
    )


def aleksi_like() -> CaseFile:
    """Tampere, one adult, rent 780 + utilities 25, unemployed with part-time wages: September's
    wages 812,50 and other income 597,60 (the yleistuki payment), carried forward; yleistuki
    37,21 a day from 1.5.2026 (open-ended); housing allowance 412 EUR from 1.9.2026 to 30.4.2027
    on a stated 1 650 EUR income (the synthetic letter, D3)."""
    return case(
        household(rent="780.00", utilities="25.00"),
        fact("situation.main", "unemployed"),
        fact("benefits.receives_yleistuki", True),
        wages("2026-09", "812.50"),
        other_income("2026-09", "597.60"),
        decisions=(
            decision(BenefitCode.YLEISTUKI, "2026-05-01", None, "37.21"),
            decision(
                BenefitCode.HOUSING_ALLOWANCE, "2026-09-01", "2027-04-30", "412.00", basis="1650.00"
            ),
        ),
        withholding=_payslip_rate(),
    )


def full_time_worker() -> CaseFile:
    """Tampere, one adult, rent 600, no utilities, full-time work, September's wages 2 500 carried
    forward, no payslip (gross as net), no decisions."""
    return case(
        household(rent="600.00"),
        fact("situation.main", "full_time_work"),
        wages("2026-09", "2500.00"),
    )


def unemployed_non_recipient() -> CaseFile:
    """Tampere, one adult, rent 600, no utilities, unemployed, not receiving yleistuki,
    September's wages 0 carried forward, no payslip, no decisions."""
    return case(
        household(rent="600.00"),
        fact("situation.main", "unemployed"),
        wages("2026-09", "0.00"),
    )


BASELINES = {
    "aleksi_like": aleksi_like,
    "full_time_worker": full_time_worker,
    "unemployed_non_recipient": unemployed_non_recipient,
}


def baseline_of(case_file: CaseFile, current_month: date = NOVEMBER) -> Baseline:
    return baseline_from_case(case_file, current_month, served_parameters(), REFERENCE_TABLES)


def baseline(name: str, current_month: date = NOVEMBER) -> Baseline:
    return baseline_of(BASELINES[name](), current_month)


def run_on(
    kind: ScenarioType,
    inputs: Mapping[str, object],
    on: Baseline,
    spec: ScenarioSpec | None = None,
) -> ScenarioResult:
    return run(spec or SPECS[kind], inputs, on, served_parameters(), REFERENCE_TABLES)
