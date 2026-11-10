"""The committed scenario examples (task 6.11): `docs/api/examples/scenario-preview.json` (the
preview of a job for Aleksi) and `scenario-saved.json` (the same scenario saved), built by the
views' own mapping from Aleksi's case file in memory, as `benefits-seeded.json` is. Every id is a
uuid5, so the files are the same each time.

Rewrite them with
`WRITE_EXAMPLES=1 uv run pytest tests/queries/test_queries_scenarios_examples.py`.
"""

import json
import os
import sys
from datetime import UTC, date, datetime
from itertools import count
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "rules"))

import test_rules_assess_personas as personas
from rules_support import served_parameters

from raindeer.commands._scenarios import ScenarioRequest, typed_inputs
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.models import Scenario
from raindeer.domain.statuses import ScenarioStatus
from raindeer.domain.values import Money
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import ScenarioResult, baseline_from_case, run
from raindeer.queries.scenarios import (
    ScenarioDetail,
    ScenarioResultView,
    result_citations,
    result_view,
    scenario_item,
)
from raindeer.scenarios.catalog import scenario_specs

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
# The demo clock's month (ADR-0027), as for the Benefits example.
OCTOBER = date(2026, 10, 1)
SAVED_AT = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)
# A job at 1 600 EUR a month from November for three months, replacing the part-time one.
REQUEST = ScenarioRequest.model_validate(
    {
        "type": "take_job",
        "inputs": {
            "gross_monthly_pay": {"cents": 160_000},
            "work_time": "full_time",
            "start_month": "2026-11-01",
            "duration": "three_months",
            "replaces_current_job": True,
        },
    }
)


def _uuid(name: str) -> str:
    return f"raindeer-test:scenario-examples:{name}"


def _result(monkeypatch: pytest.MonkeyPatch) -> ScenarioResult:
    numbers = count()
    monkeypatch.setattr(personas, "new_id", lambda: uuid5(NAMESPACE_URL, _uuid(str(next(numbers)))))
    case = personas._Built("aleksi").case()
    parameters = served_parameters()
    spec = scenario_specs()[ScenarioType.TAKE_JOB]
    baseline = baseline_from_case(case, OCTOBER, parameters, REFERENCE_TABLES)
    return run(spec, typed_inputs(spec, REQUEST.inputs), baseline, parameters, REFERENCE_TABLES)


def _views(result: ScenarioResult) -> tuple[ScenarioResultView, ScenarioDetail]:
    keys = result_citations(result)
    resolved = {key: uuid5(NAMESPACE_URL, f"raindeer-test:{key[0]}:{key[1]}") for key in keys}
    preview = result_view(result, resolved)
    scenario = Scenario(
        id=uuid5(NAMESPACE_URL, _uuid("scenario")),
        user_id=uuid5(NAMESPACE_URL, _uuid("user")),
        origin_event_id=uuid5(NAMESPACE_URL, _uuid("event")),
        created_at=SAVED_AT,
        updated_at=SAVED_AT,
        type=REQUEST.type,
        inputs=REQUEST.model_dump(mode="json")["inputs"],
        results=result.to_json(),
        rules_version=result.rules_version,
        status=ScenarioStatus.SAVED,
    )
    detail = ScenarioDetail(**dict(scenario_item(scenario, result)), result=preview)
    return preview, detail


def _json(view: ScenarioResultView | ScenarioDetail) -> str:
    return json.dumps(view.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def test_the_committed_examples_are_what_the_views_build_from_aleksis_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    preview, detail = _views(_result(monkeypatch))
    files = {"scenario-preview.json": _json(preview), "scenario-saved.json": _json(detail)}
    if os.environ.get("WRITE_EXAMPLES"):
        for name, built in files.items():
            (EXAMPLES / name).write_text(built, encoding="utf-8")

    for name, built in files.items():
        assert (EXAMPLES / name).read_text(encoding="utf-8") == built, (
            f"{name}: rerun with WRITE_EXAMPLES=1"
        )
    # November to January at 1 600 EUR: wages and the housing allowance change.
    november = preview.months[1]
    assert november.scenario_wages is not None
    assert november.scenario_wages.value == Money(cents=160_000)
    housing = next(b for b in november.benefits if b.benefit is BenefitCode.HOUSING_ALLOWANCE)
    assert housing.difference is not None and housing.difference.value < Money.zero()
    assert detail.result == preview
    # Confirming also writes February, the month after the job, with the income from before.
    (earned,) = [c for c in preview.changes if c.fact_key == "income.earned_monthly_gross"]
    assert (earned.months, earned.restore_month) == (3, date(2027, 2, 1))


def test_wages_carried_forward_and_the_totals_built_on_them_are_estimates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Aleksi's latest wages are September's: October's are carried forward (D17). November's
    # job pay is told by the user.
    preview, _ = _views(_result(monkeypatch))
    october, november = preview.months[0], preview.months[1]

    assert october.baseline_wages is not None and october.baseline_total is not None
    assert october.baseline_wages.provenance is ProvenanceKind.ESTIMATED
    assert october.baseline_total.provenance is ProvenanceKind.ESTIMATED
    assert november.scenario_wages is not None
    assert november.scenario_wages.provenance is ProvenanceKind.USER
