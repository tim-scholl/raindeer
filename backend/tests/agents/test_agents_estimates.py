"""AI estimates in a What if answer (ADR-0033, task 11.5): the code checks a model-written estimate
passes before any judge (each input found in its source, the working recomputed, no amount the
engines compute), and `verify_estimate`'s three runs against a scripted judge."""

import json
from datetime import date
from decimal import Decimal
from typing import Any, get_args
from uuid import UUID

import httpx2
import pytest
from agent_support import ScriptedModel, make_client, tool_context
from claims_support import AS_OF, NOW, Run, decision, passage
from pydantic import SecretStr, ValidationError

from raindeer.agents.estimates import (
    AMOUNT_TOLERANCE,
    JUDGE_RUNS,
    EstimateJudgement,
    EstimateReason,
    EstimateRefusal,
    EstimateSources,
    EstimateVerdict,
    ModelEstimate,
    PersonMessage,
    check_estimate,
    estimate_prompt,
    load_estimate_sources,
    verify_estimate,
    written_numbers,
)
from raindeer.agents.tools import READ_TOOLS, ToolOutput, ToolParameter, ToolSimulation
from raindeer.agents.tools import parameter_id as tool_parameter_id
from raindeer.commands._framework import CommandServices
from raindeer.domain.claims import TextRun
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    ParameterUnit,
    ServedParameter,
)
from raindeer.domain.estimates import (
    ChangesSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSectionSource,
    EstimateSimulationSource,
    WorkingRefusal,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import check_free_changes
from raindeer.domain.statuses import DecisionStatus, FactStatus
from raindeer.domain.values import IntegerValue, Money, MoneyValue
from raindeer.engines.rules.assess import BENEFITS
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import ChangesResult, baseline_from_case, free_change_limits
from raindeer.engines.scenarios import run_changes as engine_run_changes
from raindeer.evals.rules import personas
from raindeer.evals.rules.support import served_parameters
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelUnavailableError
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.pii import redact

TOOLS = {tool.name: tool for tool in READ_TOOLS}
QUESTION = PersonMessage(id=new_id(), text="TEST Vuokrani nousee 850 euroon. Paljonko enemmän?")


# --- builders ----------------------------------------------------------------------------------


def fact(key: str, value: Any) -> Fact:
    return Fact(
        id=new_id(),
        user_id=new_id(),
        origin_event_id=new_id(),
        created_at=NOW,
        updated_at=NOW,
        key=key,
        value=value,
        status=FactStatus.CONFIRMED,
        source_type=ProvenanceKind.USER,
    )


def served(
    name: str = "housing_allowance.max_costs.group_2.persons_1",
    value: str = "447",
    unit: ParameterUnit = ParameterUnit.EUR,
    section: UUID | None = None,
) -> ServedParameter:
    source = (
        ExternalParameterSource(
            title="TEST Kela",
            url="https://www.kela.fi/test",
            published=date(2026, 1, 1),
            read_on=date(2026, 1, 2),
            snapshot="kela/test.txt",
        )
        if section is None
        else CorpusParameterSource(section_version_id=section)
    )
    return ServedParameter(
        name=name,
        value=Decimal(value),
        unit=unit,
        valid_from=date(2026, 1, 1),
        valid_to=date(2027, 1, 1),
        source=source,
        source_quote="TEST lainaus 447.",
        reviewed_by="owner",
        reviewed_on=date(2026, 1, 2),
    )


def simulation() -> tuple[ChangesSimulation, ChangesResult]:
    """Aleksi takes a job at 1600 EUR a month from October 2026, from his file in memory."""
    month = date(2026, 9, 1)
    case = personas.PersonaCaseFile("aleksi").case()
    baseline = baseline_from_case(case, month, served_parameters(), REFERENCE_TABLES)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    given = [
        {"fact_key": "income.earned_monthly_gross", "value": 1600, "first_month": "2026-10-01"}
    ]
    changes = check_free_changes(given, limits, month)
    result = engine_run_changes(changes, baseline, served_parameters(), REFERENCE_TABLES)
    return ChangesSimulation(id=new_id(), changes=changes, result=result.to_json()), result


class EstimateRun(Run):
    """A What if run's evidence and the stored objects and messages an estimate reads."""

    def __init__(self) -> None:
        super().__init__()
        self.facts: dict[UUID, Fact] = {}
        self.messages: list[PersonMessage] = [QUESTION]

    def returned_fact(self, found: Fact, output: str = "{}") -> str:
        ref = ObjectRef(type=ObjectType.FACT, id=found.id)
        self.evidence.add(ToolOutput(text=redact(output), objects=(ref,)))
        self.facts[found.id] = found
        return self.handles.handle(found.id)

    def read_parameter(self, parameter: ServedParameter) -> str:
        found = ToolParameter(id=tool_parameter_id(parameter), parameter=parameter)
        self.evidence.add(ToolOutput(text=redact("{}"), results=(found,)))
        return self.handles.handle(found.id)

    def simulated(self, made: tuple[ChangesSimulation, ChangesResult], output: str = "{}") -> str:
        found = ToolSimulation(simulation=made[0], result=made[1], text=redact(output))
        self.evidence.add(ToolOutput(text=redact(output), results=(found,)))
        return self.handles.handle(made[0].id)

    @property
    def estimate_sources(self) -> EstimateSources:
        return EstimateSources(
            facts=self.facts, decisions=self.decisions, messages=tuple(self.messages)
        )

    def check(self, data: dict[str, Any], id: UUID | None = None) -> Estimate | EstimateRefusal:  # type: ignore[override]
        written = ModelEstimate.model_validate(data)
        return check_estimate(
            written, self.evidence, self.handles, self.estimate_sources, id=id or new_id()
        )


def message_input(name: str, value: str = "850", unit: str = "eur_per_month") -> dict[str, Any]:
    return {"name": name, "value": value, "unit": unit, "source": {"type": "message"}}


def step(
    name: str, operation: str, operands: list[str], result: str, **extra: Any
) -> dict[str, Any]:
    return {"name": name, "operation": operation, "operands": operands, "result": result, **extra}


def written(
    inputs: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    amount: str,
    **changes: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "subject": "TEST vuokran nousu kuukaudessa",
        "unit": "eur_per_month",
        "amount": amount,
        "benefit": None,
        "month": None,
        "inputs": inputs,
        "steps": steps,
        "assumptions": ["TEST nykyinen vuokra pysyy."],
    }
    return data | changes


def rent_rise(run: EstimateRun, **changes: Any) -> dict[str, Any]:
    """850 (the question) - 780 (the rent fact) = 70 EUR a month."""
    rent = run.returned_fact(fact("housing.rent_monthly", MoneyValue(value=Money(cents=78_000))))
    inputs = [
        message_input("new_rent"),
        {
            "name": "current_rent",
            "value": "780.00",
            "unit": "eur_per_month",
            "source": {"type": "case", "ref": rent},
        },
    ]
    steps = [step("rise", "subtract", ["new_rent", "current_rent"], "70.00")]
    return written(inputs, steps, "70.00", **changes)


def checked(result: Estimate | EstimateRefusal) -> Estimate:
    assert isinstance(result, Estimate), result
    return result


# --- numbers in a text -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("enintään 447 e/kk", "447"),
        ("enintään 1 019 e/kk", "1019"),
        ("enintään 1\u00a0019 e/kk", "1019"),
        ("enintään 1\u202f019,50 euroa", "1019.50"),
        ("37,21 e/pv", "37.21"),
        ("21,5 työpäivää", "21.5"),
        ("72,2 prosenttia", "72.2"),
        ("högst 1 188 euro", "1188"),
        ("at most 1,019.50 euros", "1019.50"),
        ("37.21 euros a day", "37.21"),
        ("5 %", "5"),
        ("1.1. - 28.2.2026 596,32 euroa", "596.32"),
    ],
)
def test_a_number_is_read_in_finnish_swedish_and_english_formats(text: str, number: str) -> None:
    assert Decimal(number) in written_numbers(text)


@pytest.mark.parametrize(
    ("text", "not_read"),
    [
        ("780,50", {"780", "50"}),
        ("780.50 e", {"50", "780"}),
        ("1,234.56", {"1.234", "56", "234", "1"}),
        ("1.234,56", {"1", "1.234", "234.56", "234"}),
        ("0,5 %", {"0", "5"}),
        ("50 m2", {"2"}),
        ("15.11.2026", {"15.11", "15", "11", "2026", "11.2026"}),
        ("1 234.56", {"1", "234", "234.56", "1234"}),
        ("1 234.56 €", {"1", "234", "234.56", "1234"}),
    ],
)
def test_no_number_is_read_inside_another(text: str, not_read: set[str]) -> None:
    found = written_numbers(text)
    assert found.isdisjoint(Decimal(value) for value in not_read), found


def test_the_readings_of_a_number_are_its_formats_only() -> None:
    assert written_numbers("780,50") == frozenset({Decimal("780.50")})
    assert written_numbers("780.50 e") == frozenset({Decimal("780.50")})
    assert written_numbers("1,234.56") == frozenset({Decimal("1234.56")})
    assert written_numbers("0,5 %") == frozenset({Decimal("0.5")})
    assert written_numbers("50 m2") == frozenset({Decimal(50)})
    assert written_numbers("1 234.56 €") == frozenset()
    # Finnish and Swedish write thousands with a space: a point between them reads as nothing.
    assert written_numbers("1.234,56") == frozenset()
    # Read in both formats, as nothing tells them apart.
    assert written_numbers("1,019") == frozenset({Decimal("1.019"), Decimal(1019)})


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("780e", "780"),
        ("780e/kk", "780"),
        ("780,50e", "780.50"),
        ("780eur", "780"),
        ("780euroa", "780"),
        ("37,21e/pv", "37.21"),
        ("50m2", "50"),
    ],
)
def test_a_unit_glued_to_a_number_leaves_it_readable(text: str, number: str) -> None:
    assert written_numbers(text) == frozenset({Decimal(number)})


def test_digits_glued_after_a_letter_are_not_a_number() -> None:
    assert written_numbers("m2") == frozenset()


def test_digits_split_by_a_space_read_as_one_number_when_grouped_in_thousands() -> None:
    # As the parameter seed reads quotes: a quote can't hide 3 and 100 in 3 100.
    assert written_numbers("3 100 euroa") == frozenset({Decimal(3100)})
    assert written_numbers("2 henkilöä") == frozenset({Decimal(2)})


def test_a_text_without_digits_has_no_numbers() -> None:
    assert written_numbers("viisi prosenttiyksikköä") == frozenset()


# --- the checks: a passing estimate ------------------------------------------------------------


def test_an_estimate_whose_inputs_are_in_their_sources_becomes_the_domains() -> None:
    run = EstimateRun()
    id = new_id()

    found = checked(run.check(rent_rise(run), id))

    assert found.id == id
    assert found.amount == Money(cents=7_000)
    assert [run.text for run in found.subject] == ["TEST vuokran nousu kuukaudessa"]
    new_rent, current_rent = found.inputs
    assert new_rent.source == EstimateMessageSource(message_id=QUESTION.id)
    (fact_id,) = run.facts
    assert current_rent.source == EstimateCaseSource(
        object=ObjectRef(type=ObjectType.FACT, id=fact_id)
    )
    assert current_rent.value == Decimal("780.00")
    assert found.steps[0].result == Decimal("70.00")


def test_each_source_type_is_read_into_its_domain_source() -> None:
    run = EstimateRun()
    section = passage(statute_id="1412/1997", section_key="9", subsections=("TEST 72,2 %.",))
    section_handle = run.retrieve(section)
    parameter = served(name="toimeentulotuki.basic_amount_single", value="578.43")
    parameter_handle = run.read_parameter(parameter)
    made = simulation()
    simulation_handle = run.simulated(made)
    sixth = made[1].months[5].total_difference
    assert sixth is not None
    sixth_euros = str(Decimal(sixth.cents) / 100)
    inputs = [
        {
            "name": "basic",
            "value": "578.43",
            "unit": "eur_per_month",
            "source": {"type": "parameter", "ref": parameter_handle},
        },
        {
            "name": "share",
            "value": "72.2",
            "unit": "percent",
            "source": {"type": "section_version", "ref": section_handle},
        },
        {
            "name": "sixth_month",
            "value": sixth_euros,
            "unit": "eur_per_month",
            "source": {
                "type": "simulation",
                "ref": simulation_handle,
                "slot": "simulation.m6.total_difference",
            },
        },
    ]
    total = Decimal("578.43") * Decimal("0.722") + Decimal(sixth_euros)
    steps = [
        step("child", "multiply", ["basic", "share"], "417.62646"),
        step("sum", "add", ["child", "sixth_month"], str(total)),
        step("rounded", "round", ["sum"], str(total.quantize(Decimal("0.01"))), places=2),
    ]
    amount = str(total.quantize(Decimal("0.01")))

    found = checked(run.check(written(inputs, steps, amount)))

    basic, share, sixth_month = (item.source for item in found.inputs)
    assert basic == EstimateParameterSource(
        name=parameter.name,
        value=parameter.value,
        unit=parameter.unit,
        valid_from=parameter.valid_from,
        valid_to=parameter.valid_to,
        source=parameter.source,
    )
    assert share == EstimateSectionSource(section_version_id=section.section_version_id)
    assert sixth_month == EstimateSimulationSource(
        simulation_id=made[0].id, slot="simulation.m6.total_difference"
    )


def test_a_decisions_amount_is_read_from_the_stored_decision() -> None:
    run = EstimateRun()
    stored = decision()  # 412.00 EUR, income basis 980.00 EUR a month
    handle = run.returned(stored)
    inputs = [
        {
            "name": "allowance",
            "value": "412",
            "unit": "eur_per_month",
            "source": {"type": "case", "ref": handle, "field": "amount"},
        },
        message_input("months", "12", "months"),
    ]
    run.messages.append(PersonMessage(id=new_id(), text="TEST vuodessa eli 12 kuukaudessa"))
    steps = [step("year", "multiply", ["allowance", "months"], "4944")]

    found = checked(run.check(written(inputs, steps, "4944", unit="eur")))

    assert found.inputs[0].source == EstimateCaseSource(
        object=ObjectRef(type=ObjectType.DECISION, id=stored.id), field="amount"
    )


def test_a_number_the_person_wrote_is_read_from_their_newest_message_holding_it() -> None:
    run = EstimateRun()
    earlier = PersonMessage(id=new_id(), text="TEST vuokra 850 euroa")
    later = PersonMessage(id=new_id(), text="TEST ja vielä: 850 euroa")
    run.messages = [earlier, later, PersonMessage(id=new_id(), text="TEST paljonko?")]

    found = checked(run.check(rent_rise(run)))

    assert found.inputs[0].source == EstimateMessageSource(message_id=later.id)


def test_a_benefit_named_outside_the_six_months_is_not_the_engines() -> None:
    run = EstimateRun()
    # AS_OF is 1.9.2026: the engines show September to February.
    found = run.check(rent_rise(run, benefit="housing_allowance", month="2027-03-01"))
    assert isinstance(found, Estimate)


# --- the checks: each refusal ------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [{"subject": "TEST vuokra 850 euroa"}, {"assumptions": ["TEST vuokra pysyy 12 kk."]}],
    ids=["subject", "assumption"],
)
def test_a_digit_in_the_subject_or_an_assumption_refuses_the_estimate(
    changes: dict[str, Any],
) -> None:
    run = EstimateRun()
    assert run.check(rent_rise(run, **changes)) is EstimateRefusal.DIGIT


def test_an_inputs_and_a_steps_label_in_the_persons_language_are_kept() -> None:
    # Task 11.10a: the person reads labels, not the model's identifiers.
    run = EstimateRun()
    data = rent_rise(run)
    data["inputs"][0]["label"] = "TEST Uusi vuokra"
    data["steps"][0]["label"] = "TEST Vuokran nousu"

    found = checked(run.check(data))

    assert found.inputs[0].label == TextRun(text="TEST Uusi vuokra")
    assert found.inputs[1].label is None
    assert found.steps[0].label == TextRun(text="TEST Vuokran nousu")


def test_a_blank_label_is_none() -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data["inputs"][0]["label"] = "   "
    assert checked(run.check(data)).inputs[0].label is None


@pytest.mark.parametrize("part", ["inputs", "steps"])
def test_a_digit_in_a_label_refuses_the_estimate(part: str) -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data[part][0]["label"] = "TEST vuokra 2027"
    assert run.check(data) is EstimateRefusal.DIGIT


@pytest.mark.parametrize(
    ("benefit", "month", "unit"),
    [
        ("housing_allowance", "2026-09-01", "eur_per_month"),
        ("yleistuki", "2027-02-01", "eur_per_month"),
        ("toimeentulotuki", "2026-11-01", "eur"),
        ("housing_allowance", None, "eur_per_month"),
        ("housing_allowance", None, "eur"),
    ],
    ids=[
        "first month",
        "sixth month",
        "a month's sum",
        "a monthly amount without a month",
        "a sum without a month",
    ],
)
def test_a_benefit_in_one_of_the_six_months_is_the_engines(
    benefit: str, month: str | None, unit: str
) -> None:
    run = EstimateRun()
    data = rent_rise(run, benefit=benefit, month=month, unit=unit)
    assert run.check(data) is EstimateRefusal.ENGINE_COVERS


@pytest.mark.parametrize("month", ["2026-09-15", "syyskuu", "2026-13-01"])
def test_a_month_not_written_as_its_first_day_refuses_the_estimate(month: str) -> None:
    run = EstimateRun()
    data = rent_rise(run, benefit="housing_allowance", month=month)
    assert run.check(data) is EstimateRefusal.INVALID_MONTH


@pytest.mark.parametrize(
    ("where", "value"),
    [
        ("input", "850,00"),
        ("input", "NaN"),
        ("input", "1e999999"),
        ("input", "1234567890123456789"),
        ("result", "70.0000001"),
        ("amount", "70.005"),
        ("amount", "seventy"),
    ],
)
def test_a_value_that_isnt_a_decimal_number_refuses_the_estimate(where: str, value: str) -> None:
    run = EstimateRun()
    data = rent_rise(run)
    if where == "input":
        data["inputs"][0]["value"] = value
    elif where == "result":
        data["steps"][0]["result"] = value
    else:
        data["amount"] = value
    assert run.check(data) is EstimateRefusal.INVALID_NUMBER


def test_whole_numbers_may_be_written_as_json_integers() -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data["inputs"][0]["value"] = 850
    data["steps"][0]["result"] = 70
    data["amount"] = 70
    assert isinstance(run.check(data), Estimate)


def test_a_float_fails_the_schema_not_one_estimate() -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data["amount"] = 70.5
    with pytest.raises(ValidationError):
        ModelEstimate.model_validate(data)


@pytest.mark.parametrize(
    "change",
    [
        {"input_name": "Current Rent"},
        {"step": {"places": None, "operation": "round", "operands": ["rise"]}},
        {"step": {"operands": ["new_rent", "current_rent", "new_rent"]}},
        {"step": {"places": 2}},
        {"step": {"unit": "days"}},
    ],
    ids=["name", "round without places", "three operands to subtract", "places", "last unit"],
)
def test_malformed_working_refuses_the_estimate(change: dict[str, Any]) -> None:
    run = EstimateRun()
    data = rent_rise(run)
    if "input_name" in change:
        data["inputs"][0]["name"] = change["input_name"]
    else:
        data["steps"][0] |= change["step"]
    assert run.check(data) is EstimateRefusal.INVALID_WORKING


@pytest.mark.parametrize("ref", ["ref-99", "rent", "0190a2d4-7b1c-7cc4-8f41-53c4f2e09a51"])
def test_a_source_ref_no_tool_gave_out_is_an_unknown_reference(ref: str) -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data["inputs"][1]["source"]["ref"] = ref
    assert run.check(data) is EstimateRefusal.UNKNOWN_REFERENCE


def _with_source(run: EstimateRun, source: dict[str, Any], **item: Any) -> dict[str, Any]:
    data = rent_rise(run)
    data["inputs"][1] = {"name": "current_rent", "value": "780.00", "unit": "eur_per_month"} | {
        "source": source,
        **item,
    }
    return data


@pytest.mark.parametrize("kind", ["case", "parameter", "section_version", "simulation"])
def test_a_source_of_another_kind_than_the_handle_names_was_not_returned(kind: str) -> None:
    run = EstimateRun()
    # A handle the run gave out for a passage: no object, parameter or simulation.
    other = run.retrieve(passage(subsections=("TEST 780,00",)))
    if kind == "section_version":
        other = run.read_parameter(served(value="780"))
    source: dict[str, Any] = {"type": kind, "ref": other}
    if kind == "simulation":
        source["slot"] = "simulation.m1.total_difference"
    assert run.check(_with_source(run, source)) is EstimateRefusal.SOURCE_NOT_RETURNED


def test_an_object_the_run_returned_but_not_stored_was_not_returned() -> None:
    run = EstimateRun()
    gone = new_id()
    run.evidence.add_object(ObjectRef(type=ObjectType.FACT, id=gone), redact("{}"))
    source = {"type": "case", "ref": run.handles.handle(gone)}
    assert run.check(_with_source(run, source)) is EstimateRefusal.SOURCE_NOT_RETURNED


@pytest.mark.parametrize(
    "changes",
    [{"valid_from": date(2026, 9, 2)}, {"valid_to": AS_OF}, {"repealed": True}],
    ids=["not yet in force", "no longer in force", "repealed"],
)
def test_a_section_not_served_on_as_of_refuses_the_estimate(changes: dict[str, Any]) -> None:
    run = EstimateRun()
    handle = run.retrieve(passage(subsections=("TEST 780,00 euroa",), **changes))
    source = {"type": "section_version", "ref": handle}
    assert run.check(_with_source(run, source)) is EstimateRefusal.SECTION_NOT_SERVED


def test_a_value_not_in_the_stored_fact_refuses_the_estimate() -> None:
    run = EstimateRun()
    data = rent_rise(run)
    data["inputs"][1]["value"] = "800"
    data["steps"][0]["result"] = "50"
    data["amount"] = "50"
    assert run.check(data) is EstimateRefusal.VALUE_NOT_IN_SOURCE


@pytest.mark.parametrize(
    ("field", "value"),
    [("amount", "780.00"), ("income_basis_monthly", "780.00"), ("period", "780.00"), (None, "412")],
    ids=["another amount", "another field", "no number", "no field"],
)
def test_a_value_not_in_the_decisions_field_refuses_the_estimate(
    field: str | None, value: str
) -> None:
    run = EstimateRun()
    handle = run.returned(decision())
    source = {"type": "case", "ref": handle, "field": field}
    data = _with_source(run, source, value=value)
    if value != "780.00":
        data["steps"][0]["result"] = str(Decimal(850) - Decimal(value))
        data["amount"] = data["steps"][0]["result"]
    assert run.check(data) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_a_dismissed_decisions_amount_is_not_a_source() -> None:
    run = EstimateRun()
    handle = run.returned(decision(amount=Money(cents=78_000), status=DecisionStatus.DISMISSED))
    source = {"type": "case", "ref": handle, "field": "amount"}
    assert run.check(_with_source(run, source)) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_a_count_fact_is_read_as_its_number() -> None:
    run = EstimateRun()
    adults = run.returned_fact(fact("household.adults", IntegerValue(value=2)))
    data = rent_rise(run)
    data["inputs"].append(
        {
            "name": "adults",
            "value": "2",
            "unit": "persons",
            "source": {"type": "case", "ref": adults},
        }
    )
    data["steps"].append(step("each", "divide", ["rise", "adults"], "35"))
    data["amount"] = "35"
    assert isinstance(run.check(data), Estimate)
    data["inputs"][-1]["value"] = "3"
    assert run.check(data) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_an_amount_read_as_a_count_refuses_the_estimate() -> None:
    run = EstimateRun()
    rent = run.returned_fact(fact("housing.rent_monthly", MoneyValue(value=Money(cents=78_000))))
    data = _with_source(run, {"type": "case", "ref": rent}, unit="persons")
    assert run.check(data) is EstimateRefusal.UNIT_MISMATCH


def test_a_count_read_as_an_amount_refuses_the_estimate() -> None:
    run = EstimateRun()
    adults = run.returned_fact(fact("household.adults", IntegerValue(value=2)))
    data = _with_source(run, {"type": "case", "ref": adults}, value="2")
    data["steps"][0]["result"] = data["amount"] = "848"
    assert run.check(data) is EstimateRefusal.UNIT_MISMATCH


def test_a_parameter_input_has_the_parameters_value() -> None:
    run = EstimateRun()
    handle = run.read_parameter(served(value="780.50"))
    source = {"type": "parameter", "ref": handle}
    assert run.check(_with_source(run, source)) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_a_per_cent_parameter_read_as_money_refuses_the_estimate() -> None:
    run = EstimateRun()
    handle = run.read_parameter(served(value="780", unit=ParameterUnit.PERCENT))
    source = {"type": "parameter", "ref": handle}
    assert run.check(_with_source(run, source)) is EstimateRefusal.UNIT_MISMATCH


def test_a_number_not_written_in_the_cited_passage_refuses_the_estimate() -> None:
    run = EstimateRun()
    handle = run.retrieve(passage(subsections=("TEST enintään 781 euroa.",)))
    source = {"type": "section_version", "ref": handle}
    assert run.check(_with_source(run, source)) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_a_whole_number_inside_a_number_with_cents_is_not_found() -> None:
    run = EstimateRun()
    handle = run.retrieve(passage(subsections=("TEST vuokra 780,50 €.",)))
    source = {"type": "section_version", "ref": handle}
    assert run.check(_with_source(run, source, value="780")) is EstimateRefusal.VALUE_NOT_IN_SOURCE


def test_a_number_written_in_the_cited_passage_is_found() -> None:
    run = EstimateRun()
    handle = run.retrieve(passage(subsections=("TEST enintään 780,00 euroa.",)))
    source = {"type": "section_version", "ref": handle}
    assert isinstance(run.check(_with_source(run, source)), Estimate)


def test_a_number_the_person_didnt_write_refuses_the_estimate() -> None:
    run = EstimateRun()
    run.messages = [PersonMessage(id=new_id(), text="TEST vuokrani nousee.")]
    assert run.check(rent_rise(run)) is EstimateRefusal.VALUE_NOT_IN_SOURCE


@pytest.mark.parametrize(
    ("slot", "unit", "refusal"),
    [
        ("simulation.m1.total_difference", "eur_per_month", EstimateRefusal.VALUE_NOT_IN_SOURCE),
        ("simulation.m7.total_difference", "eur_per_month", EstimateRefusal.VALUE_NOT_IN_SOURCE),
        ("simulation.m6.total_difference", "days", EstimateRefusal.UNIT_MISMATCH),
    ],
    ids=["another month's value", "no such slot", "not money"],
)
def test_a_simulation_input_has_its_slots_value_as_money(
    slot: str, unit: str, refusal: EstimateRefusal
) -> None:
    run = EstimateRun()
    made = simulation()
    sixth, first = made[1].months[5].total_difference, made[1].months[0].total_difference
    assert sixth is not None and first is not None and sixth != first
    value = str(Decimal(sixth.cents) / 100)
    source = {"type": "simulation", "ref": run.simulated(made), "slot": slot}
    data = _with_source(run, source, value=value, unit=unit)
    data["steps"][0]["result"] = str(Decimal(850) - Decimal(value))
    data["amount"] = str(Decimal(850) - Decimal(value))
    assert run.check(data) is refusal


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"steps": [step("new_rent", "subtract", ["new_rent", "current_rent"], "70")]}, "dup"),
        ({"steps": [step("rise", "subtract", ["new_rent", "old_rent"], "70")]}, "operand"),
        ({"steps": [step("rise", "divide", ["new_rent", "zero"], "70")]}, "zero"),
        ({"steps": [step("rise", "subtract", ["new_rent", "current_rent"], "70.01")]}, "result"),
        ({"amount": "70.01"}, "amount"),
    ],
    ids=["duplicate name", "unknown operand", "division by zero", "result", "amount"],
)
def test_working_that_doesnt_recompute_refuses_the_estimate_with_its_reason(
    change: dict[str, Any], refusal: str
) -> None:
    run = EstimateRun()
    run.messages.append(PersonMessage(id=new_id(), text="TEST nolla 0"))
    data = rent_rise(run) | change
    data["inputs"].append(message_input("zero", "0", "number"))
    if refusal == "result":
        data["amount"] = "70.01"
    expected = {
        "dup": EstimateRefusal.DUPLICATE_NAME,
        "operand": EstimateRefusal.UNKNOWN_OPERAND,
        "zero": EstimateRefusal.DIVISION_BY_ZERO,
        "result": EstimateRefusal.RESULT_MISMATCH,
        "amount": EstimateRefusal.AMOUNT_MISMATCH,
    }
    assert run.check(data) is expected[refusal]


def test_values_beyond_the_working_precision_are_out_of_range() -> None:
    run = EstimateRun()
    run.messages = [PersonMessage(id=new_id(), text="TEST 999999999999")]
    inputs = [message_input(name, "999999999999", "number") for name in ("a", "b", "c")]
    steps = [step("product", "multiply", ["a", "b", "c"], "1")]
    assert run.check(written(inputs, steps, "1")) is EstimateRefusal.OUT_OF_RANGE


def test_every_working_refusal_has_an_estimate_refusal() -> None:
    assert {r.value for r in WorkingRefusal} <= {r.value for r in EstimateRefusal}


# --- the stored objects an estimate reads ------------------------------------------------------


async def test_estimate_sources_are_the_stored_facts_and_decisions_the_run_returned(
    services: CommandServices,
) -> None:
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")
    ctx = tool_context(services, user_id)
    run = EstimateRun()
    listed = await TOOLS["list_facts"].run(ctx, TOOLS["list_facts"].arguments())
    run.evidence.add(listed)
    async with open_view(services, user_id) as view:
        timeline = await load_timeline(view)
    decision_id = next(e.source_decision_id for e in timeline.entries if e.kind == "deadline")
    assert decision_id is not None
    got = await TOOLS["get_decision"].run(
        ctx, TOOLS["get_decision"].arguments(decision_id=decision_id)
    )
    run.evidence.add(got)
    gone = ObjectRef(type=ObjectType.FACT, id=new_id())
    run.evidence.add_object(gone, redact("{}"))

    found = await load_estimate_sources(services, user_id, run.evidence, (QUESTION,))

    fact_ids = {ref.id for ref in listed.objects}
    assert set(found.facts) == fact_ids
    rents = [f for f in found.facts.values() if f.key == "housing.rent_monthly"]
    assert rents and all(isinstance(f.value, MoneyValue) for f in rents)
    assert set(found.decisions) == {decision_id}
    assert found.decisions[decision_id].amount is not None
    assert found.messages == (QUESTION,)


# --- the judge ---------------------------------------------------------------------------------


def judge_answer(verdict: str, reason: str, amount: str | None) -> dict[str, Any]:
    content = json.dumps({"verdict": verdict, "reason": reason, "amount": amount})
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


def run_number(messages: list[dict[str, Any]]) -> int:
    instruction: str = messages[1]["content"]
    return next(n for n in range(1, JUDGE_RUNS + 1) if f"check {n} of" in instruction)


def by_run(*answers: dict[str, Any]) -> ScriptedModel:
    """Answers by the run number in the instruction, so concurrency doesn't reorder them; an
    answer is used for its run's retry too."""

    def answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
        return answers[run_number(messages) - 1]

    return ScriptedModel([answer] * (2 * JUDGE_RUNS))


SUPPORTED = judge_answer("supported", "stated", "70.00")


async def verify(model: ScriptedModel, run: EstimateRun, data: dict[str, Any]) -> Any:
    estimate = checked(run.check(data))
    async with make_client(model) as client:
        return await verify_estimate(
            client, estimate, run.evidence, run.handles, tuple(run.messages)
        )


async def test_three_runs_each_carry_their_run_number() -> None:
    run = EstimateRun()
    model = by_run(SUPPORTED, SUPPORTED, SUPPORTED)

    result = await verify(model, run, rent_rise(run))

    assert len(model.bodies) == JUDGE_RUNS
    assert sorted(run_number(body["messages"]) for body in model.bodies) == [1, 2, 3]
    assert len({json.dumps(body, sort_keys=True) for body in model.bodies}) == JUDGE_RUNS
    assert {body["model"] for body in model.bodies} == {"raindeer-verify"}
    assert {body["response_format"]["json_schema"]["name"] for body in model.bodies} == {
        "EstimateJudgement"
    }
    assert result.kept and result.alias is Alias.VERIFY
    assert estimate_prompt().alias is Alias.VERIFY


@pytest.mark.parametrize(
    ("answers", "kept"),
    [
        ((SUPPORTED, SUPPORTED, judge_answer("unsupported", "wrong_rule", "90.00")), True),
        ((SUPPORTED, judge_answer("supported", "stated", "71.00"), SUPPORTED), True),
        ((SUPPORTED, judge_answer("supported", "stated", "69.00"), SUPPORTED), True),
        (
            (
                SUPPORTED,
                judge_answer("supported", "stated", "71.01"),
                judge_answer("unsupported", "engine_covers", None),
            ),
            False,
        ),
        (
            (
                judge_answer("unsupported", "input_misused", "70.00"),
                SUPPORTED,
                judge_answer("unsupported", "not_stated", None),
            ),
            False,
        ),
    ],
    ids=["two of three", "one euro off", "one euro off below", "beyond a euro", "one of three"],
)
async def test_kept_when_two_runs_support_it_within_a_euro(
    answers: tuple[dict[str, Any], ...], kept: bool
) -> None:
    run = EstimateRun()
    result = await verify(by_run(*answers), run, rent_rise(run))
    assert result.kept is kept
    assert Decimal(1) == AMOUNT_TOLERANCE


@pytest.mark.parametrize(
    "invalid",
    [
        judge_answer("supported", "stated", None),
        judge_answer("supported", "wrong_rule", "70.00"),
        judge_answer("unsupported", "stated", "70.00"),
        judge_answer("supported", "stated", "70,00"),
        judge_answer("maybe", "stated", "70.00"),
    ],
    ids=["no amount", "supported not stated", "stated not supported", "comma", "verdict"],
)
async def test_an_answer_invalid_twice_counts_as_not_supporting(invalid: dict[str, Any]) -> None:
    run = EstimateRun()
    unsupported = judge_answer("unsupported", "not_stated", None)

    kept = await verify(by_run(SUPPORTED, invalid, SUPPORTED), run, rent_rise(run))
    dropped = await verify(by_run(SUPPORTED, invalid, unsupported), run, rent_rise(run))

    assert kept.kept and kept.judgements[1] is None
    assert not dropped.kept and dropped.judgements[1] is None


def test_a_judgement_supported_holds_its_amount() -> None:
    found = EstimateJudgement.model_validate(
        {"verdict": "supported", "reason": "stated", "amount": "417.6265"}
    )
    assert (found.verdict, found.reason, found.amount) == (
        EstimateVerdict.SUPPORTED,
        EstimateReason.STATED,
        "417.6265",
    )
    assert found.euros() == Decimal("417.6265")


async def test_a_model_error_fails_the_verification() -> None:
    run = EstimateRun()
    estimate = checked(run.check(rent_rise(run)))
    client = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=httpx2.MockTransport(lambda request: httpx2.Response(503)),
        max_retries=0,
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )
    async with client:
        with pytest.raises(ModelUnavailableError):
            await verify_estimate(client, estimate, run.evidence, run.handles, (QUESTION,))


async def test_the_judge_reads_the_question_the_estimate_and_its_sources_never_its_results() -> (
    None
):
    run = EstimateRun()
    facts = '{"facts": [{"id": "ref-1", "key": "housing.rent_monthly", "value": "780.00"}]}'
    rent = run.returned_fact(
        fact("housing.rent_monthly", MoneyValue(value=Money(cents=78_000))), facts
    )
    max_costs = served()
    parameter_handle = run.read_parameter(max_costs)
    data = written(
        [
            message_input("new_rent"),
            {
                "name": "current_rent",
                "value": "780.00",
                "unit": "eur_per_month",
                "source": {"type": "case", "ref": rent},
            },
            {
                "name": "max_costs",
                "value": "447",
                "unit": "eur_per_month",
                "source": {"type": "parameter", "ref": parameter_handle},
            },
        ],
        [
            step("rise", "subtract", ["new_rent", "current_rent"], "70.00"),
            step("above", "subtract", ["new_rent", "max_costs"], "403"),
            step("both", "add", ["rise", "above"], "473.00"),
        ],
        "473.00",
    )
    model = by_run(*[judge_answer("supported", "stated", "473.00")] * 3)

    await verify(model, run, data)

    body = next(b for b in model.bodies if run_number(b["messages"]) == 1)
    system, instruction, question, estimate, *sources = body["messages"]
    assert system["role"] == "system" and "engine_covers" in system["content"]
    assert (
        instruction["content"]
        == "Check the estimate against its sources. This is check 1 of three.\n"
    )
    assert question["content"] == QUESTION.text
    shown = json.loads(estimate["content"])
    assert shown == {
        "estimate_of": {"eur_per_month": "TEST vuokran nousu kuukaudessa"},
        "engine_months": {"first": "2026-09-01", "last": "2027-02-01"},
        "inputs": {
            "new_rent": {"eur_per_month": "850", "source": 0},
            "current_rent": {"eur_per_month": "780.00", "source": 1, "reads": {"value": rent}},
            "max_costs": {
                "eur_per_month": "447",
                "source": 2,
                "reads": {"parameter": parameter_handle},
            },
        },
        "assumptions": ["TEST nykyinen vuokra pysyy."],
    }
    # The writer's working and amount stay with the writer.
    assert "473" not in json.dumps(body["messages"][2:]) and "403" not in json.dumps(body)
    assert sources[0]["content"] == facts
    parameter = json.loads(sources[1]["content"])
    assert parameter["parameters"][0]["name"] == max_costs.name
    assert parameter["parameters"][0]["value"] == "447"
    assert len(sources) == 2


async def test_the_judge_reads_a_passage_and_a_parameters_retrieved_section_as_public_text() -> (
    None
):
    run = EstimateRun()
    section = passage(
        statute_id="1412/1997",
        section_key="9",
        label="9 §",
        heading="Perusosan suuruus",
        subsections=("TEST 10-17-vuotiaalla lapsella 72,2 prosenttia.",),
    )
    section_handle = run.retrieve(section)
    rate_section = passage(subsections=("TEST 70 prosenttia",))
    run.retrieve(rate_section)
    rate = served(
        name="housing_allowance.support_rate",
        value="70",
        unit=ParameterUnit.PERCENT,
        section=rate_section.section_version_id,
    )
    rate_handle = run.read_parameter(rate)
    data = written(
        [
            message_input("new_rent"),
            {
                "name": "share",
                "value": "72.2",
                "unit": "percent",
                "source": {"type": "section_version", "ref": section_handle},
            },
            {
                "name": "rate",
                "value": "70",
                "unit": "percent",
                "source": {"type": "parameter", "ref": rate_handle},
            },
        ],
        [
            step("part", "multiply", ["new_rent", "share"], "613.7"),
            step("covered", "multiply", ["part", "rate"], "429.59"),
        ],
        "429.59",
    )
    model = by_run(*[judge_answer("supported", "stated", "429.59")] * 3)

    await verify(model, run, data)

    sources = model.bodies[0]["messages"][4:]
    assert sources[0]["content"].endswith("\nTEST 10-17-vuotiaalla lapsella 72,2 prosenttia.")
    assert "1412/1997" in sources[0]["content"]
    assert json.loads(sources[1]["content"])["parameters"][0]["name"] == rate.name
    assert sources[2]["content"].endswith("TEST 70 prosenttia")
    assert len(sources) == 3


async def test_the_judge_reads_a_simulation_and_another_message_redacted() -> None:
    run = EstimateRun()
    made = simulation()
    output = '{"simulation": "ref-1", "total_difference": "TEST"}'
    handle = run.simulated(made, output)
    sixth = made[1].months[5].total_difference
    assert sixth is not None
    value = str(Decimal(sixth.cents) / 100)
    earlier = PersonMessage(id=new_id(), text="TEST testi.henkilo@example.com: 12 kuukautta")
    run.messages = [earlier, QUESTION]
    year = Decimal(value) * 12
    data = written(
        [
            {
                "name": "sixth_month",
                "value": value,
                "unit": "eur_per_month",
                "source": {
                    "type": "simulation",
                    "ref": handle,
                    "slot": "simulation.m6.total_difference",
                },
            },
            message_input("months", "12", "months"),
        ],
        [step("year", "multiply", ["sixth_month", "months"], str(year))],
        str(year.quantize(Decimal("0.01"))),
        unit="eur",
    )
    model = by_run(*[judge_answer("supported", "stated", str(year))] * 3)

    await verify(model, run, data)

    body = model.bodies[0]
    shown = json.loads(body["messages"][3]["content"])
    assert shown["inputs"]["sixth_month"] == {
        "eur_per_month": value,
        "source": 1,
        "reads": {"simulation.m6.total_difference": handle},
    }
    assert shown["inputs"]["months"] == {"months": "12", "source": 2}
    simulation_text, message_text = (m["content"] for m in body["messages"][4:])
    assert json.loads(simulation_text) == json.loads(output)
    assert message_text == "TEST [EMAIL]: 12 kuukautta"


def test_an_estimate_names_the_benefits_the_engines_compute() -> None:
    field = ModelEstimate.model_fields["benefit"].annotation
    (literal, _none) = get_args(field)
    assert set(get_args(literal)) == {benefit.value for benefit in BENEFITS}
