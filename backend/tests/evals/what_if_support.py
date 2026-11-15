"""Helpers for the What if eval's tests (task 11.8): a persona's case file in memory, as the rules
eval builds it, and the engine on a case's expected inputs or changes against it. For runs built
by hand; the eval itself reads the seeded case file (`runner.expected_result`)."""

from collections.abc import Iterable
from functools import cache

from raindeer.domain.corpus import ServedParameter
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    Baseline,
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    run,
    run_changes,
)
from raindeer.evals.rules.personas import PersonaCaseFile
from raindeer.evals.rules.support import served_parameters
from raindeer.evals.seed import load_persona
from raindeer.evals.what_if.questions import CatalogCase, CombinedCase, free_changes
from raindeer.scenarios.catalog import scenario_specs


@cache
def persona_baseline(persona: str) -> tuple[Baseline, tuple[ServedParameter, ...]]:
    """The persona's file in memory from its seeding month, with the reviewed parameters. Cached:
    a result names the file's objects by id, so one file per persona, as in a run. Not the seeded
    file: for Jari it gives other amounts (it skips intake's validation, `rules/personas.py`), so
    the case file's `differences` are checked against the seeded one
    (test_eval_what_if_questions.py)."""
    month = load_persona(persona).seeded_on.replace(day=1)
    parameters = served_parameters()
    case = PersonaCaseFile(persona).case()
    return baseline_from_case(case, month, parameters, REFERENCE_TABLES), parameters


def engine_result(
    case: CatalogCase | CombinedCase, baseline: Baseline, parameters: Iterable[ServedParameter]
) -> ScenarioResult | ChangesResult:
    served = tuple(parameters)
    if isinstance(case, CatalogCase):
        spec = scenario_specs()[case.expected.type]
        return run(spec, case.expected.inputs, baseline, served, REFERENCE_TABLES)
    changes = free_changes(case, baseline.current_month)
    return run_changes(changes, baseline, served, REFERENCE_TABLES)
