"""The claims' code checks and the slot resolver (ADR-0024, task 7.11): each check refuses its
case, and every slot the agent eval allows resolves from a stored object with its provenance."""

import json
from datetime import date
from decimal import Decimal
from functools import cache
from typing import Any

import pytest
from claims_support import AS_OF, CATALOG, Run, checked, deadline, decision, passage, slot, text

from raindeer.agents.claims import (
    ESTIMATE_SLOT,
    SIMULATION_SLOT_NAMES,
    SLOT_READERS,
    CheckedClaim,
    ClaimRefusal,
    ModelClaim,
    RunEvidence,
    SlotSources,
    WhatIfClaim,
    WhatIfClaimKind,
    check_what_if_claim,
    resolve_slot,
)
from raindeer.agents.handles import estimate_cite
from raindeer.agents.tools import ToolOutput, ToolParameter, ToolSimulation, parameter_id
from raindeer.commands._scenarios import ScenarioRequest, typed_inputs
from raindeer.domain.chat import ChatAnswerContent, ChatAnswerKind
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    CatalogCitation,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    ParameterSource,
    ParameterUnit,
    ServedParameter,
)
from raindeer.domain.estimates import (
    CatalogSimulation,
    ChangesSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    Simulation,
    StepOperation,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DecisionField, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import check_free_changes
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus
from raindeer.domain.values import (
    DatePeriod,
    DateValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.engines.rules.assess import BENEFITS
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    Baseline,
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    free_change_limits,
    run,
    run_changes,
)
from raindeer.evals.agents.refs import SLOT_NAMES
from raindeer.evals.rules import personas
from raindeer.evals.rules.support import served_parameters
from raindeer.queries.scenarios import changes_result_view, result_view
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.pii import redact

# --- citations -------------------------------------------------------------------------------


def test_a_legal_claim_cites_a_section_the_run_retrieved() -> None:
    run = Run()
    found = passage()
    handle = run.retrieve(found)
    result = checked(
        run.check({"kind": "legal", "parts": [text("TEST valitus.")], "cites": [handle]})
    )
    assert result.claim.kind is ClaimKind.LEGAL
    assert result.claim.parts == (TextRun(text="TEST valitus."),)
    assert result.claim.citations == (SectionCitation(section_version_id=found.section_version_id),)
    assert result.slots == ()


def test_a_cite_named_twice_is_cited_once() -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = checked(
        run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle, handle]})
    )
    assert len(result.claim.citations) == 1


@pytest.mark.parametrize("written", ["Kolmekymmentä 30 päivää.", "Arabic ٣ digit.", "Half ½."])
def test_a_digit_in_a_text_run_refuses_the_claim(written: str) -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = run.check({"kind": "legal", "parts": [text(written)], "cites": [handle]})
    assert result is ClaimRefusal.DIGIT


@pytest.mark.parametrize(
    "cite", ["ref-99", "938/2014 34 §", "0190d6a4-5c2e-7cc3-9a5e-2b8a1f0e4d11"]
)
def test_a_cite_no_tool_gave_out_is_an_unknown_reference(cite: str) -> None:
    run = Run()
    run.retrieve(passage())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [cite]})
    assert result is ClaimRefusal.UNKNOWN_REFERENCE


def test_a_legal_claim_citing_an_object_cites_no_retrieved_section() -> None:
    run = Run()
    handle = run.returned(decision())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_RETRIEVED


def test_a_handle_of_a_section_no_tool_returned_is_not_retrieved() -> None:
    # The handle exists (an id in some result), but no corpus tool returned the passage.
    run = Run()
    handle = run.handles.handle(new_id())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_RETRIEVED


def test_a_section_in_force_from_as_of_is_served_until_its_end() -> None:
    # Validity is half-open (ADR-0020): from its first day, up to the day it ends.
    run = Run()
    handle = run.retrieve(passage(valid_from=AS_OF, valid_to=date(2026, 9, 2)))
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert not isinstance(result, ClaimRefusal)


@pytest.mark.parametrize(
    "changes",
    [
        {"valid_from": date(2026, 9, 2)},
        {"valid_to": date(2026, 9, 1)},
        {"repealed": True, "subsections": ()},
    ],
    ids=["not yet in force", "ended", "repealed"],
)
def test_a_section_not_served_on_as_of_refuses_the_claim(changes: dict[str, Any]) -> None:
    run = Run()
    handle = run.retrieve(passage(**changes))
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_SERVED


def test_a_case_claim_cites_an_object_a_tool_returned() -> None:
    run = Run()
    found = decision()
    handle = run.returned(found)
    result = checked(run.check({"kind": "case", "parts": [text("TEST.")], "cites": [handle]}))
    assert result.claim.citations == (
        ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=found.id)),
    )


def test_a_case_claim_citing_a_section_cites_no_returned_object() -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = run.check({"kind": "case", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


def test_a_catalog_claim_cites_a_known_entry() -> None:
    run = Run()
    result = checked(
        run.check({"kind": "catalog", "parts": [text("TEST.")], "cites": ["referral.legal_aid"]})
    )
    assert result.claim.citations == (CatalogCitation(entry="referral.legal_aid"),)


@pytest.mark.parametrize("entry", ["referral.tax_office", "not an entry", "ref-1"])
def test_a_catalog_entry_not_offered_refuses_the_claim(entry: str) -> None:
    run = Run()
    run.retrieve(passage())
    result = run.check({"kind": "catalog", "parts": [text("TEST.")], "cites": [entry]})
    assert result is ClaimRefusal.CATALOG_UNKNOWN


# --- slots -----------------------------------------------------------------------------------


def test_the_resolver_covers_every_slot_the_agent_eval_allows() -> None:
    assert set(SLOT_READERS) == SLOT_NAMES


EXPECTED = {
    "decision.amount": (MoneyValue(value=Money(cents=41_200)), None),
    "decision.period": (
        PeriodValue(value=DatePeriod(start=date(2026, 9, 1), end=date(2027, 8, 31))),
        None,
    ),
    "decision.income_basis_monthly": (
        MoneyValue(value=Money(cents=98_000)),
        SlotUnit.EUR_PER_MONTH,
    ),
    "decision.decision_date": (DateValue(value=date(2026, 8, 28)), None),
    "decision.sent_date": (DateValue(value=date(2026, 8, 29)), None),
    "decision.appeal.period_days": (IntegerValue(value=30), SlotUnit.DAYS),
    "deadline.due_date": (DateValue(value=date(2026, 10, 5)), None),
}


@pytest.mark.parametrize("name", sorted(SLOT_NAMES))
def test_every_allowed_slot_resolves_from_its_object(name: str) -> None:
    source = decision()
    due = deadline(source)
    ref = due.id if name.startswith("deadline.") else source.id
    sources = SlotSources(decisions={source.id: source}, deadlines={due.id: due}, subject=None)
    resolved = resolve_slot(ValueSlot(slot=name, ref=ref), sources)
    assert resolved is not None
    value, unit = EXPECTED[name]
    assert (resolved.value, resolved.unit, resolved.ref) == (value, unit, ref)
    expected = ProvenanceKind.CALCULATED if name == "deadline.due_date" else ProvenanceKind.DOCUMENT
    assert resolved.provenance is expected


def test_a_corrected_field_is_the_users_value() -> None:
    source = decision(corrected_fields=(DecisionField.AMOUNT,))
    sources = SlotSources(decisions={source.id: source}, deadlines={}, subject=None)
    resolved = resolve_slot(ValueSlot(slot="decision.amount", ref=source.id), sources)
    assert resolved is not None and resolved.provenance is ProvenanceKind.USER
    period = resolve_slot(ValueSlot(slot="decision.period", ref=source.id), sources)
    assert period is not None and period.provenance is ProvenanceKind.DOCUMENT


def test_a_case_claim_with_slots_resolves_them_in_part_order() -> None:
    run = Run()
    source = decision()
    due = deadline(source)
    decision_handle, deadline_handle = run.returned(source), run.returned(due)
    result = checked(
        run.check(
            {
                "kind": "case",
                "parts": [
                    text("TEST tuki on "),
                    slot("decision.amount", decision_handle),
                    text(" ja valitus viimeistään "),
                    slot("deadline.due_date", deadline_handle),
                    text("."),
                ],
                "cites": [decision_handle, deadline_handle],
            }
        )
    )
    assert [s.slot for s in result.slots] == ["decision.amount", "deadline.due_date"]
    assert result.claim.parts[1] == ValueSlot(slot="decision.amount", ref=source.id)
    assert result.claim.parts[3] == ValueSlot(slot="deadline.due_date", ref=due.id)


def test_a_decision_slot_without_ref_reads_the_subject_decision() -> None:
    run = Run()
    source = decision()
    handle = run.returned(source)
    run.subject = source.id
    result = checked(
        run.check(
            {"kind": "case", "parts": [text("TEST "), slot("decision.amount")], "cites": [handle]}
        )
    )
    # Stored with the subject's id, so a later read needs no subject.
    assert result.claim.parts[1] == ValueSlot(slot="decision.amount", ref=source.id)


def test_a_subject_decision_no_tool_returned_refuses_the_claim() -> None:
    # Stored and set as the subject, but neither a tool nor the caller gave it to the run.
    run = Run()
    cited = run.returned(decision())
    subject = decision()
    run.decisions[subject.id] = subject
    run.subject = subject.id
    result = run.check(
        {"kind": "case", "parts": [text("TEST "), slot("decision.amount")], "cites": [cited]}
    )
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


@pytest.mark.parametrize(
    "name", ["decision.amount", "deadline.due_date"], ids=["no subject", "deadline without ref"]
)
def test_a_slot_without_ref_or_subject_does_not_resolve(name: str) -> None:
    run = Run()
    handle = run.returned(decision())
    result = run.check({"kind": "case", "parts": [text("TEST "), slot(name)], "cites": [handle]})
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_a_slot_reading_an_object_no_tool_returned_refuses_the_claim() -> None:
    run = Run()
    cited = run.returned(decision())
    other = run.handles.handle(new_id())
    result = run.check(
        {"kind": "case", "parts": [slot("decision.amount", other)], "cites": [cited]}
    )
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


def test_a_slot_ref_no_tool_gave_out_is_an_unknown_reference() -> None:
    run = Run()
    cited = run.returned(decision())
    result = run.check(
        {"kind": "case", "parts": [slot("decision.amount", "ref-42")], "cites": [cited]}
    )
    assert result is ClaimRefusal.UNKNOWN_REFERENCE


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("decision.unknown_value", {}),
        ("Decision Amount", {}),
        ("deadline.due_date", {}),  # a deadline slot naming a decision
        ("decision.sent_date", {"sent_date": None}),
        ("decision.appeal.period_days", {"appeal": None}),
        ("decision.amount", {"status": DecisionStatus.DISMISSED}),
    ],
    ids=["unknown name", "not a slot name", "wrong object", "empty", "no appeal", "dismissed"],
)
def test_a_slot_without_a_stored_value_refuses_the_claim(
    name: str, changes: dict[str, Any]
) -> None:
    run = Run()
    handle = run.returned(decision(**changes))
    result = run.check({"kind": "case", "parts": [slot(name, handle)], "cites": [handle]})
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_a_dismissed_deadline_has_no_due_date_to_say() -> None:
    run = Run()
    source = decision()
    handle = run.returned(deadline(source, status=DeadlineStatus.DISMISSED))
    result = run.check(
        {"kind": "case", "parts": [slot("deadline.due_date", handle)], "cites": [handle]}
    )
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_the_evidence_keeps_every_distinct_output_of_an_object() -> None:
    # A summary in a list, then the object's own detail: the judge reads both.
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    ref = ObjectRef(type=ObjectType.DECISION, id=new_id())
    evidence.add(ToolOutput(text=redact('{"summary": true}'), objects=(ref,)))
    evidence.add(ToolOutput(text=redact('{"detail": true}'), objects=(ref,)))
    evidence.add(ToolOutput(text=redact('{"summary": true}'), objects=(ref,)))
    assert evidence.objects[ref] == ('{"summary": true}', '{"detail": true}')
    assert evidence.object_ref(ref.id) == ref


def test_the_written_kinds_are_the_domains_but_calculation() -> None:
    # The chat agent's, explainer's and drafter's output schemas keep their three kinds (phase
    # 11's R1); the What if assistant's calculation claims are written another way (task 11.4).
    from raindeer.agents import claims as written

    assert {k.value for k in written.ClaimKind} == {k.value for k in ClaimKind} - {"calculation"}


# --- the What if assistant's claims (ADR-0033, task 11.4) ------------------------------------

OCTOBER = date(2026, 10, 1)
MAX_COSTS = "housing_allowance.max_costs.group_1.persons_1"
# tests/engines/scenarios/cases/changes.yaml: aleksi_takes_a_job_and_moves_to_helsinki.
JOB_AND_MOVE: list[dict[str, Any]] = [
    {
        "fact_key": "income.earned_monthly_gross",
        "value": 1600,
        "first_month": "2026-12-01",
        "months": 3,
    },
    {
        "fact_key": "situation.main",
        "value": "full_time_work",
        "first_month": "2026-12-01",
        "months": 3,
    },
    {"fact_key": "housing.rent_monthly", "value": 950, "first_month": "2027-01-01"},
    {"fact_key": "housing.municipality", "value": "091", "first_month": "2027-01-01"},
]
TAKE_JOB: dict[str, Any] = {
    "gross_monthly_pay": Money(cents=160_000),
    "work_time": "full_time",
    "start_month": "2026-11-01",
    "duration": "three_months",
    "replaces_current_job": True,
}


@cache
def _aleksi() -> Baseline:
    """Aleksi's file in memory, October 2026, with D12's reviewed parameters."""
    case = personas.PersonaCaseFile("aleksi").case()
    return baseline_from_case(case, OCTOBER, served_parameters(), REFERENCE_TABLES)


def _changes_simulation(given: list[dict[str, Any]]) -> tuple[ChangesSimulation, ChangesResult]:
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    changes = check_free_changes(given, limits, OCTOBER)
    result = run_changes(changes, _aleksi(), served_parameters(), REFERENCE_TABLES)
    return ChangesSimulation(id=new_id(), changes=changes, result=result.to_json()), result


def _catalog_simulation() -> tuple[CatalogSimulation, ScenarioResult]:
    spec = scenario_specs()[ScenarioType.TAKE_JOB]
    request = ScenarioRequest(type=ScenarioType.TAKE_JOB, inputs=TAKE_JOB)
    inputs = typed_inputs(spec, request.inputs)
    result = run(spec, inputs, _aleksi(), served_parameters(), REFERENCE_TABLES)
    simulation = CatalogSimulation(
        id=new_id(),
        type=ScenarioType.TAKE_JOB,
        inputs=request.model_dump(mode="json")["inputs"],
        result=result.to_json(),
    )
    return simulation, result


def _served(
    name: str = MAX_COSTS,
    value: str = "563",
    unit: str = "eur",
    source: ParameterSource | None = None,
) -> ServedParameter:
    return ServedParameter(
        name=name,
        value=Decimal(value),
        unit=ParameterUnit(unit),
        valid_from=date(2026, 1, 1),
        source=source or CorpusParameterSource(section_version_id=new_id()),
        source_quote="TEST lainaus.",
        reviewed_by="owner",
        reviewed_on=date(2026, 1, 2),
    )


def _estimate() -> Estimate:
    """How much more rent a move to 950 EUR costs: 950 - 780 = 170 EUR a month."""
    return Estimate(
        id=new_id(),
        subject=(TextRun(text="TEST vuokran nousu kuukaudessa"),),
        unit=EstimateUnit.EUR_PER_MONTH,
        amount=Money(cents=17_000),
        inputs=(
            EstimateInput(
                name="new_rent",
                value=Decimal(950),
                unit=QuantityUnit.EUR_PER_MONTH,
                source=EstimateMessageSource(message_id=new_id()),
            ),
            EstimateInput(
                name="current_rent",
                value=Decimal(780),
                unit=QuantityUnit.EUR_PER_MONTH,
                source=EstimateCaseSource(object=ObjectRef(type=ObjectType.FACT, id=new_id())),
            ),
        ),
        steps=(
            EstimateStep(
                name="rise",
                operation=StepOperation.SUBTRACT,
                operands=("new_rent", "current_rent"),
                result=Decimal(170),
                unit=QuantityUnit.EUR_PER_MONTH,
            ),
        ),
    )


class WhatIfRun(Run):
    """A What if run: also the simulations and parameters its scenario tools returned, and the
    estimates that passed their checks."""

    def simulated(self, simulation: Simulation, result: ScenarioResult | ChangesResult) -> str:
        found = ToolSimulation(simulation=simulation, result=result, text=redact("{}"))
        self.evidence.add(ToolOutput(text=redact("{}"), results=(found,)))
        return self.handles.handle(simulation.id)

    def read_parameter(self, served: ServedParameter) -> str:
        found = ToolParameter(id=parameter_id(served), parameter=served)
        self.evidence.add(ToolOutput(text=redact("{}"), results=(found,)))
        return self.handles.handle(found.id)

    def retrieve_source(self, served: ServedParameter) -> str:
        """The section version a parameter is written in, retrieved."""
        assert isinstance(served.source, CorpusParameterSource)
        return self.retrieve(passage(section_version_id=served.source.section_version_id))

    def estimated(self, estimate: Estimate, position: int = 1) -> str:
        cite = estimate_cite(position)
        self.evidence.add_estimate(cite, estimate)
        return cite

    def check_what_if(self, data: dict[str, Any]) -> CheckedClaim | ClaimRefusal:
        claim = WhatIfClaim.model_validate(data)
        return check_what_if_claim(
            claim, self.evidence, self.handles, self.sources, catalog=CATALOG
        )


def _calculation(cite: str, *parts: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "calculation", "parts": [text("TEST "), *parts], "cites": [cite]}


def test_the_what_if_kinds_are_the_domains() -> None:
    assert {k.value for k in WhatIfClaimKind} == {k.value for k in ClaimKind}


def test_the_chat_agents_claim_schema_has_no_calculation() -> None:
    # R1: the What if claim is a type of its own; the chat agent's schema keeps three kinds.
    assert "calculation" not in json.dumps(ModelClaim.model_json_schema())
    assert "calculation" in json.dumps(WhatIfClaim.model_json_schema())


def _expected_simulation_values(
    result: ScenarioResult | ChangesResult,
) -> dict[str, tuple[Money, SlotUnit | None, ProvenanceKind]]:
    """Every simulation slot read from the view the thread serves (`queries.scenarios`)."""
    view = (
        result_view(result, {})
        if isinstance(result, ScenarioResult)
        else changes_result_view(result, {})
    )
    found: dict[str, tuple[Money, SlotUnit | None, ProvenanceKind]] = {}
    if view.total_difference is not None:
        total = view.total_difference
        found["simulation.total_difference"] = (total.value, None, total.provenance)
    for number, month in enumerate(view.months, start=1):
        prefix = f"simulation.m{number}"
        sourced = {
            "wages": month.scenario_wages,
            "baseline_total": month.baseline_total,
            "scenario_total": month.scenario_total,
            "total_difference": month.total_difference,
        }
        for item in month.benefits:
            sourced[f"{item.benefit}.baseline"] = item.baseline.amount
            sourced[f"{item.benefit}.scenario"] = item.scenario.amount
            sourced[f"{item.benefit}.difference"] = item.difference
        for name, value in sourced.items():
            if value is not None:
                found[f"{prefix}.{name}"] = (value.value, SlotUnit.EUR_PER_MONTH, value.provenance)
    return found


def test_the_simulation_slots_are_named_for_every_month_benefit_and_side() -> None:
    sides = {f"{b}.{s}" for b in BENEFITS for s in ("baseline", "scenario", "difference")}
    month = sides | {"wages", "baseline_total", "scenario_total", "total_difference"}
    expected = {f"simulation.m{n}.{name}" for n in range(1, 7) for name in month}
    assert expected | {"simulation.total_difference"} == SIMULATION_SLOT_NAMES


@pytest.mark.parametrize("kind", ["catalog", "changes"])
def test_every_simulation_slot_resolves_from_the_result_it_cites(kind: str) -> None:
    run = WhatIfRun()
    simulation, result = (
        _catalog_simulation() if kind == "catalog" else _changes_simulation(JOB_AND_MOVE)
    )
    handle = run.simulated(simulation, result)
    expected = _expected_simulation_values(result)
    # Aleksi's six months have every amount: each slot name reads a value.
    assert set(expected) == SIMULATION_SLOT_NAMES
    for name, (value, unit, provenance) in expected.items():
        claim = run.check_what_if(_calculation(handle, slot(name, handle)))
        result_claim = checked(claim)
        assert result_claim.claim.kind is ClaimKind.CALCULATION
        assert result_claim.claim.citations == (
            CalculationCitation(result=CalculationResult.SIMULATION, result_id=simulation.id),
        )
        (resolved,) = result_claim.slots
        assert (resolved.value, resolved.unit, resolved.provenance) == (
            MoneyValue(value=value),
            unit,
            provenance,
        ), name
        assert result_claim.claim.parts[1] == ValueSlot(slot=name, ref=simulation.id)


def test_a_scenarios_own_wages_are_the_users() -> None:
    run = WhatIfRun()
    simulation, result = _changes_simulation(JOB_AND_MOVE)
    handle = run.simulated(simulation, result)
    # December: the job's pay, told in the question.
    resolved = checked(run.check_what_if(_calculation(handle, slot("simulation.m3.wages", handle))))
    (wages,) = resolved.slots
    assert wages.value == MoneyValue(value=Money(cents=160_000))
    assert wages.provenance is ProvenanceKind.USER


def test_an_estimates_value_is_an_ai_estimate() -> None:
    run = WhatIfRun()
    estimate = _estimate()
    cite = run.estimated(estimate, 2)
    result = checked(run.check_what_if(_calculation(cite, slot("estimate.value", cite))))
    assert result.claim.citations == (
        CalculationCitation(result=CalculationResult.ESTIMATE, result_id=estimate.id),
    )
    (resolved,) = result.slots
    assert (resolved.value, resolved.unit, resolved.provenance, resolved.ref) == (
        MoneyValue(value=Money(cents=17_000)),
        SlotUnit.EUR_PER_MONTH,
        ProvenanceKind.AI_ESTIMATE,
        estimate.id,
    )


def test_a_slot_without_ref_reads_the_one_result_its_claim_cites() -> None:
    run = WhatIfRun()
    simulation, result = _changes_simulation(JOB_AND_MOVE)
    handle = run.simulated(simulation, result)
    resolved = checked(run.check_what_if(_calculation(handle, slot("simulation.total_difference"))))
    assert resolved.claim.parts[1] == ValueSlot(
        slot="simulation.total_difference", ref=simulation.id
    )


def test_a_slot_without_ref_on_a_claim_citing_two_results_does_not_resolve() -> None:
    run = WhatIfRun()
    first = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    second = run.simulated(*_catalog_simulation())
    claim = _calculation(first, slot("simulation.total_difference"))
    claim["cites"].append(second)
    assert run.check_what_if(claim) is ClaimRefusal.UNRESOLVED_SLOT


@pytest.mark.parametrize("name", sorted(SIMULATION_SLOT_NAMES | {ESTIMATE_SLOT}))
def test_a_calculation_slot_reading_a_result_its_claim_doesnt_cite_refuses_it(name: str) -> None:
    run = WhatIfRun()
    cited = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    other = run.simulated(*_catalog_simulation())
    estimate = run.estimated(_estimate())
    ref = estimate if name == ESTIMATE_SLOT else other
    result = run.check_what_if(_calculation(cited, slot(name, ref)))
    assert result is ClaimRefusal.RESULT_NOT_CITED


@pytest.mark.parametrize("cite", ["parameter", "decision", "section", "estimate"])
def test_a_calculation_claim_cites_only_a_result_of_the_run(cite: str) -> None:
    run = WhatIfRun()
    handles = {
        "parameter": run.read_parameter(_served()),
        "decision": run.returned(decision()),
        "section": run.retrieve(passage()),
        # An estimate the checks dropped is not in the evidence.
        "estimate": estimate_cite(3),
    }
    result = run.check_what_if(_calculation(handles[cite]))
    assert result is ClaimRefusal.RESULT_NOT_RETURNED


@pytest.mark.parametrize("cite", ["ref-99", "estimate-x", "simulation"])
def test_a_calculation_cite_no_tool_gave_out_is_an_unknown_reference(cite: str) -> None:
    run = WhatIfRun()
    run.simulated(*_changes_simulation(JOB_AND_MOVE))
    assert run.check_what_if(_calculation(cite)) is ClaimRefusal.UNKNOWN_REFERENCE


@pytest.mark.parametrize(
    "name",
    [
        "simulation.m7.housing_allowance.scenario",
        "simulation.m0.wages",
        "simulation.m1.other.scenario",
        "simulation.m1.wages.baseline",
        "simulation.difference",
        "estimate.value",  # an estimate's slot on a simulation
    ],
)
def test_a_simulation_slot_the_result_has_no_value_for_does_not_resolve(name: str) -> None:
    run = WhatIfRun()
    handle = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    result = run.check_what_if(_calculation(handle, slot(name, handle)))
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_a_month_without_a_difference_has_no_value_to_say() -> None:
    run = WhatIfRun()
    simulation, result = _changes_simulation(JOB_AND_MOVE)
    months = list(result.months)
    months[0] = months[0].model_copy(update={"total_difference": None})
    gap = result.model_copy(update={"months": tuple(months), "total_difference": None})
    handle = run.simulated(simulation, gap)
    for name in ("simulation.m1.total_difference", "simulation.total_difference"):
        result_claim = run.check_what_if(_calculation(handle, slot(name, handle)))
        assert result_claim is ClaimRefusal.UNRESOLVED_SLOT, name


@pytest.mark.parametrize("kind", ["legal", "case"])
def test_only_a_calculation_claim_shows_a_results_value(kind: str) -> None:
    run = WhatIfRun()
    handle = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    cite = run.retrieve(passage()) if kind == "legal" else run.returned(decision())
    for name, ref in [
        ("simulation.total_difference", handle),
        ("estimate.value", run.estimated(_estimate())),
    ]:
        claim = {"kind": kind, "parts": [text("TEST "), slot(name, ref)], "cites": [cite]}
        assert run.check_what_if(claim) is ClaimRefusal.RESULT_NOT_CITED, name


@pytest.mark.parametrize(
    ("unit", "value", "expected"),
    [
        ("eur", "563", (MoneyValue(value=Money(cents=56_300)), None)),
        ("eur", "37.21", (MoneyValue(value=Money(cents=3_721)), None)),
        ("days", "30", (IntegerValue(value=30), SlotUnit.DAYS)),
    ],
)
def test_a_legal_claim_names_a_parameters_value(
    unit: str, value: str, expected: tuple[Any, SlotUnit | None]
) -> None:
    run = WhatIfRun()
    served = _served(value=value, unit=unit)
    handle = run.read_parameter(served)
    section = run.retrieve_source(served)
    result = checked(
        run.check_what_if(
            {"kind": "legal", "parts": [slot("parameter.value", handle)], "cites": [section]}
        )
    )
    (resolved,) = result.slots
    assert (resolved.value, resolved.unit) == expected
    assert resolved.ref == parameter_id(served)
    # From the law: the section a reviewed parameter cites, which its claim cites (L6).
    assert resolved.provenance is ProvenanceKind.LAW


def test_a_parameters_value_in_a_claim_not_citing_its_section_refuses_it() -> None:
    # L6: the judge reads the value against the passage it is written in.
    run = WhatIfRun()
    handle = run.read_parameter(_served())
    unrelated = run.retrieve(passage())
    claim = {"kind": "legal", "parts": [slot("parameter.value", handle)], "cites": [unrelated]}
    assert run.check_what_if(claim) is ClaimRefusal.RESULT_NOT_CITED


def test_a_parameters_value_from_outside_the_corpus_is_not_shown() -> None:
    # L6: no passage to read an external source's value against.
    run = WhatIfRun()
    external = ExternalParameterSource(
        title="TEST Kelan sivu",
        url="https://example.test/kela",
        published=date(2026, 1, 1),
        read_on=date(2026, 1, 2),
        snapshot="kela/test.html",
    )
    handle = run.read_parameter(_served(source=external))
    section = run.retrieve(passage())
    claim = {"kind": "legal", "parts": [slot("parameter.value", handle)], "cites": [section]}
    assert run.check_what_if(claim) is ClaimRefusal.RESULT_NOT_CITED


@pytest.mark.parametrize(
    ("unit", "value"),
    [("percent", "70"), ("days", "21.5"), ("eur", "0.005")],
    ids=["a per cent", "a part of a day", "a part of a cent"],
)
def test_a_parameter_value_a_slot_cant_show_does_not_resolve(unit: str, value: str) -> None:
    run = WhatIfRun()
    served = _served(value=value, unit=unit)
    handle = run.read_parameter(served)
    section = run.retrieve_source(served)
    claim = {"kind": "legal", "parts": [slot("parameter.value", handle)], "cites": [section]}
    assert run.check_what_if(claim) is ClaimRefusal.UNRESOLVED_SLOT


@pytest.mark.parametrize(
    ("kind", "refusal"),
    [
        ("calculation", ClaimRefusal.RESULT_NOT_CITED),
        ("case", ClaimRefusal.UNRESOLVED_SLOT),
    ],
)
def test_a_parameters_value_goes_in_a_legal_claim_only(kind: str, refusal: ClaimRefusal) -> None:
    run = WhatIfRun()
    handle = run.read_parameter(_served())
    cite = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    if kind == "case":
        cite = run.returned(decision())
    claim = {"kind": kind, "parts": [slot("parameter.value", handle)], "cites": [cite]}
    assert run.check_what_if(claim) is refusal


def test_a_parameter_slot_reading_no_returned_parameter_refuses_the_claim() -> None:
    run = WhatIfRun()
    section = run.retrieve(passage())
    simulation = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    for ref, refusal in [
        (simulation, ClaimRefusal.RESULT_NOT_RETURNED),
        ("ref-99", ClaimRefusal.UNKNOWN_REFERENCE),
        (None, ClaimRefusal.UNRESOLVED_SLOT),
    ]:
        claim = {"kind": "legal", "parts": [slot("parameter.value", ref)], "cites": [section]}
        assert run.check_what_if(claim) is refusal, ref


def test_a_what_if_claim_checks_its_citations_and_slots_as_a_chat_claim() -> None:
    run = WhatIfRun()
    source = decision()
    handle = run.returned(source)
    result = checked(
        run.check_what_if(
            {
                "kind": "case",
                "parts": [text("TEST tuki on "), slot("decision.amount", handle)],
                "cites": [handle],
            }
        )
    )
    assert result.claim.citations == (
        ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=source.id)),
    )
    assert (
        run.check_what_if(
            {
                "kind": "legal",
                "parts": [text("TEST 30 päivää.")],
                "cites": [run.retrieve(passage())],
            }
        )
        is ClaimRefusal.DIGIT
    )
    assert (
        run.check_what_if(
            {"kind": "catalog", "parts": [text("TEST.")], "cites": ["referral.tax_office"]}
        )
        is ClaimRefusal.CATALOG_UNKNOWN
    )


def test_a_decision_slot_in_a_calculation_claim_reads_no_cited_result() -> None:
    run = WhatIfRun()
    simulation = run.simulated(*_changes_simulation(JOB_AND_MOVE))
    handle = run.returned(decision())
    result = run.check_what_if(_calculation(simulation, slot("decision.amount", handle)))
    assert result is ClaimRefusal.RESULT_NOT_CITED


def test_checked_what_if_claims_make_an_answer_the_domain_accepts() -> None:
    # The checks hold what `ChatAnswerContent` refuses, so a checked claim can be stored.
    run = WhatIfRun()
    simulation, result = _catalog_simulation()
    handle = run.simulated(simulation, result)
    estimate = _estimate()
    cite = run.estimated(estimate)
    served = _served()
    parameter = run.read_parameter(served)
    section = run.retrieve_source(served)
    written = [
        _calculation(handle, slot("simulation.m2.housing_allowance.scenario", handle)),
        _calculation(cite, slot("estimate.value")),
        {"kind": "legal", "parts": [slot("parameter.value", parameter)], "cites": [section]},
    ]
    claims = [checked(run.check_what_if(item)) for item in written]
    content = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=tuple(ShownClaim(claim=c.claim, slots=c.slots) for c in claims),
        simulations=(simulation,),
        estimates=(estimate,),
        as_of=AS_OF,
    )
    assert len(content.claims) == 3


def test_the_evidence_keeps_the_scenario_tools_results_by_id() -> None:
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    simulation, result = _changes_simulation(JOB_AND_MOVE)
    found = ToolSimulation(simulation=simulation, result=result, text=redact('{"a": 1}'))
    served = ToolParameter(id=parameter_id(_served()), parameter=_served())
    evidence.add(ToolOutput(text=redact("{}"), results=(found, served)))
    evidence.add(ToolOutput(text=redact("{}"), results=(found,)))
    assert evidence.simulations == {simulation.id: found}
    assert evidence.parameters == {served.id: served}
    assert evidence.objects == {} and evidence.passages == {}
    estimate = _estimate()
    evidence.add_estimate(estimate_cite(1), estimate)
    assert evidence.estimates == {"estimate-1": estimate}


def test_a_parameters_id_is_the_same_for_its_period_in_every_run() -> None:
    assert parameter_id(_served()) == parameter_id(_served())
    later = _served().model_copy(update={"valid_from": date(2027, 1, 1)})
    assert parameter_id(later) != parameter_id(_served())
