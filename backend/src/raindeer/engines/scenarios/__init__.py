"""Scenarios over the rules engine (ADR-0029, task 6.10): a What if type's changes applied to six
months of the case file, baseline and scenario per benefit, totals before tax.

Pure, like `engines.rules`: the command or query passes the spec (read by
`raindeer.scenarios.catalog`), the inputs, the baseline (`baseline_from_case`), the reviewed
parameters and the reference tables. `run_changes` takes free-form changes instead of a spec
(ADR-0033, task 11.2): checked by `domain.scenarios.check_free_changes` against
`free_change_limits`.
"""

from raindeer.engines.scenarios.baseline import (
    Baseline,
    BaselineMonth,
    PaidAmount,
    baseline_from_case,
)
from raindeer.engines.scenarios.engine import free_change_limits, run, run_changes
from raindeer.engines.scenarios.result import (
    BenefitMonth,
    BenefitTrace,
    ChangesResult,
    MonthResult,
    ScenarioResult,
    Side,
)

__all__ = [
    "Baseline",
    "BaselineMonth",
    "BenefitMonth",
    "BenefitTrace",
    "ChangesResult",
    "MonthResult",
    "PaidAmount",
    "ScenarioResult",
    "Side",
    "baseline_from_case",
    "free_change_limits",
    "run",
    "run_changes",
]
