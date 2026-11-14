"""Amounts reach the What if assistant's model (ADR-0033, task 11.4; AGENTS.md rule 6).

The assistant reads the person's question and a simulation's output redacted, like any case-file
text leaving the local environment. `redact` must keep their amounts, or a hosted alias would
compute with a placeholder: every amount of a simulation's output, and of a question naming one in
Finnish, Swedish or English. A parameter list is corpus data and goes out public, unredacted.
TEST wording and synthetic values only.
"""

import json
from datetime import date
from uuid import NAMESPACE_URL, uuid5

import pytest

from raindeer.agents.handles import Handles
from raindeer.agents.tools import simulation_data
from raindeer.commands._scenarios import ScenarioRequest, typed_inputs
from raindeer.corpus.tools import public_parameters
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.scenarios import check_free_changes
from raindeer.domain.values import Money
from raindeer.engines.rules.assess import BENEFITS
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    free_change_limits,
    run,
    run_changes,
)
from raindeer.evals.rules import personas
from raindeer.evals.rules.support import served_parameters
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.pii import Placeholder, redact
from raindeer.security.public import PublicText

OCTOBER = date(2026, 10, 1)

# Five questions per language, each with the amounts it names as written.
QUESTIONS: dict[str, list[tuple[str, list[str]]]] = {
    "fi": [
        (
            "TEST Jos saisin osa-aikatyön 1 200 euron kuukausipalkalla joulukuusta, paljonko "
            "asumistukeni muuttuisi?",
            ["1 200"],
        ),
        ("TEST Vuokrani nousee 780 eurosta 850 euroon tammikuussa.", ["780", "850"]),
        (
            "TEST Puolisoni muuttaa luokseni, ja hänen bruttotulonsa ovat 2 350,50 € kuussa.",
            ["2 350,50"],
        ),
        (
            "TEST Työni loppuu maaliskuussa, ja viimeinen palkka on 1 640,25 euroa. Saanko "
            "yleistukea?",
            ["1 640,25"],
        ),
        (
            "TEST Muutan Tampereelle 650 €/kk vuokralle, vesimaksu on 25 € kuussa ja sain "
            "0,5 kk:n vuokran takuun 325 euroa takaisin.",
            ["650", "25", "0,5", "325"],
        ),
    ],
    "sv": [
        (
            "TEST Om jag får ett deltidsjobb med 1 200 euro i månaden från december, hur ändras "
            "mitt bostadsbidrag?",
            ["1 200"],
        ),
        ("TEST Hyran stiger från 780 euro till 850 euro i januari.", ["780", "850"]),
        (
            "TEST Min sambo flyttar in och hennes bruttoinkomst är 2 350,50 € per månad.",
            ["2 350,50"],
        ),
        (
            "TEST Mitt jobb tar slut i mars och den sista lönen är 1 640,25 euro. Kan jag få "
            "allmänt stöd?",
            ["1 640,25"],
        ),
        (
            "TEST Jag flyttar till Tammerfors, hyran blir 650 €/mån och vattenavgiften 25 € i "
            "månaden.",
            ["650", "25"],
        ),
    ],
    "en": [
        (
            "TEST If I took a part-time job paying 1,200 euros a month from December, how would "
            "my housing allowance change?",
            ["1,200"],
        ),
        ("TEST My rent goes up from 780 to 850 euros in January.", ["780", "850"]),
        (
            "TEST My partner moves in, and her gross income is 2,350.50 € a month.",
            ["2,350.50"],
        ),
        (
            "TEST My job ends in March and my last pay is 1,640.25 euros. Could I get yleistuki?",
            ["1,640.25"],
        ),
        (
            "TEST I'm moving to Tampere: the rent is €650 a month and water costs €25 more.",
            ["€650", "€25"],
        ),
    ],
}


@pytest.mark.parametrize(
    ("question", "amounts"),
    [item for questions in QUESTIONS.values() for item in questions],
    ids=[f"{language}-{n}" for language, items in QUESTIONS.items() for n in range(len(items))],
)
def test_the_amounts_of_a_question_survive_redaction(question: str, amounts: list[str]) -> None:
    redacted = redact(question)
    for amount in amounts:
        assert amount in redacted, amount
    assert not any(placeholder.value in redacted for placeholder in Placeholder)


def test_five_questions_per_language() -> None:
    assert {language: len(items) for language, items in QUESTIONS.items()} == {
        "fi": 5,
        "sv": 5,
        "en": 5,
    }


def _results() -> list[ScenarioResult | ChangesResult]:
    """A catalog type's and free-form changes' results on Aleksi's file in memory."""
    case = personas.PersonaCaseFile("aleksi").case()
    parameters = served_parameters()
    baseline = baseline_from_case(case, OCTOBER, parameters, REFERENCE_TABLES)
    spec = scenario_specs()[ScenarioType.TAKE_JOB]
    request = ScenarioRequest(
        type=ScenarioType.TAKE_JOB,
        inputs={
            "gross_monthly_pay": Money(cents=160_050),
            "work_time": "part_time",
            "start_month": "2026-11-01",
            "duration": "three_months",
            "replaces_current_job": True,
        },
    )
    catalog = run(spec, typed_inputs(spec, request.inputs), baseline, parameters, REFERENCE_TABLES)
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    changes = check_free_changes(
        [
            {
                "fact_key": "income.earned_monthly_gross",
                "value": 1600,
                "first_month": "2026-12-01",
                "months": 3,
            },
            {"fact_key": "housing.rent_monthly", "value": 950, "first_month": "2027-01-01"},
            {"fact_key": "housing.utilities_monthly", "value": 25, "first_month": "2027-01-01"},
            {"fact_key": "housing.municipality", "value": "091", "first_month": "2027-01-01"},
            {
                "fact_key": "household.adults",
                "mode": "add",
                "value": 1,
                "first_month": "2027-02-01",
            },
        ],
        limits,
        OCTOBER,
    )
    return [catalog, run_changes(changes, baseline, parameters, REFERENCE_TABLES)]


@pytest.mark.parametrize("result", _results(), ids=["catalog", "changes"])
def test_a_simulations_output_survives_redaction_whole(
    result: ScenarioResult | ChangesResult,
) -> None:
    text = json.dumps(simulation_data("ref-12", result), ensure_ascii=False)
    redacted = redact(text)
    # Nothing in it is anyone's name or address: every amount, month and code reaches the model.
    assert json.loads(redacted) == json.loads(text)


@pytest.mark.parametrize("benefit", BENEFITS)
def test_a_parameter_list_goes_out_public_with_its_amounts(benefit: BenefitCode) -> None:
    # Corpus data (ADR-0021, ADR-0022): not redacted, which took its names and handles for names.
    month = OCTOBER
    served = [
        p
        for p in served_parameters()
        if p.name.startswith(f"{benefit}.")
        and p.valid_from <= month
        and (p.valid_to is None or month < p.valid_to)
    ]
    assert served
    ids = [uuid5(NAMESPACE_URL, f"raindeer-test:parameter:{p.name}") for p in served]
    handles = Handles()
    text = public_parameters(benefit, month, list(zip(ids, served, strict=True)), handles)
    assert isinstance(text, PublicText)
    shown = json.loads(text)["parameters"]
    assert [p["value"] for p in shown] == [str(p.value) for p in served]
    assert [p["name"] for p in shown] == [p.name for p in served]
    assert [p["id"] for p in shown] == [handles.handle(id) for id in ids]
