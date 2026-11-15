"""The What if eval's cases (task 11.8, D12): `evals/golden/what_if/questions.yaml` against the
scenario engine, the catalog specs, the personas, the reviewed parameters and the referral
catalog.

Every engine case's expected months recompute from the engine on the persona's case file as
the seed leaves it (on the test database); every estimate case names a source for each input, finds
each value there, and its working recomputes to its amount; every referral is a catalog code.
The loader's refusals are pinned on small files.
"""

from collections import Counter
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from corpus_support import seed_rule_parameters
from raindeer.agents.estimates import written_numbers
from raindeer.agents.referrals import load_referrals
from raindeer.commands._framework import CommandServices
from raindeer.domain.estimates import (
    EstimateInput,
    EstimateMessageSource,
    EstimateStep,
    QuantityUnit,
    check_working,
)
from raindeer.domain.kinds import Locale, ScenarioType
from raindeer.domain.values import CodeValue, MoneyValue
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.reference.model import HousingAllowanceGroup
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.explain_cases import services_on
from raindeer.evals.rules.support import served_parameters
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.evals.what_if.estimate_cases import (
    FactSource,
    MessageSourceRef,
    ParameterSourceRef,
)
from raindeer.evals.what_if.questions import (
    CatalogCase,
    CombinedCase,
    EstimateCase,
    QuestionsError,
    ReferralCase,
    differences,
    euros,
    load_questions,
)
from raindeer.evals.what_if.runner import expected_result
from raindeer.scenarios.catalog import scenario_specs

QUESTIONS = load_questions()
CASES = QUESTIONS.cases
CATALOG = [c for c in CASES if isinstance(c, CatalogCase)]
COMBINED = [c for c in CASES if isinstance(c, CombinedCase)]
ESTIMATES = [c for c in CASES if isinstance(c, EstimateCase)]
REFERRALS = [c for c in CASES if isinstance(c, ReferralCase)]
# D12's counts.
PER_TYPE = 3
COUNTS = {"catalog": 12, "combined": 6, "estimate": 6, "referral": 6}
STANDING_IN = UUID(int=1)


def _id(case: object) -> str:
    return getattr(case, "id", "?")


# --- The set as a whole --------------------------------------------------------------------------


def test_the_set_has_d12s_cases() -> None:
    assert Counter(case.kind for case in CASES) == COUNTS
    types = Counter(case.expected.type for case in CATALOG)
    assert types == dict.fromkeys(ScenarioType, PER_TYPE)


def test_each_kind_is_asked_in_finnish_swedish_and_english() -> None:
    for kind in COUNTS:
        languages = {case.language for case in CASES if case.kind == kind}
        assert languages == set(Locale), kind
    for type_ in ScenarioType:
        languages = {case.language for case in CATALOG if case.expected.type is type_}
        assert languages == set(Locale), type_


def test_the_cases_are_asked_of_test_personas_only() -> None:
    for case in CASES:
        assert load_persona(case.persona).test is True


def test_every_golden_case_of_the_specs_is_paraphrased() -> None:
    specs = scenario_specs()
    paraphrased = {(c.paraphrases.type, c.paraphrases.golden) for c in CATALOG}
    golden = {(spec.type, g.name) for spec in specs.values() for g in spec.golden_cases}
    assert paraphrased == golden


# --- Engine cases --------------------------------------------------------------------------------


@pytest.fixture
async def services(db_connection: AsyncConnection) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        class_=AsyncSession,
    )
    async with factory() as session, session.begin():
        await seed_rule_parameters(session)
    yield services_on(factory)
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize("case", [*CATALOG, *COMBINED], ids=_id)
async def test_an_engine_cases_expected_months_recompute_from_the_engine(
    services: CommandServices, case: CatalogCase | CombinedCase
) -> None:
    """On the persona's case file as the seed leaves it, as the turn reads it."""
    persona = load_persona(case.persona)
    user_id = await seed_persona(services, persona, f"TEST-what-if-check-{case.id}")

    result = await expected_result(
        on_seeding_day(services, persona), user_id, case, persona.seeded_on
    )

    assert result is not None and result.current_month == persona.seeded_on.replace(day=1)
    assert differences(result) == case.expected.differences


@pytest.mark.parametrize("case", COMBINED, ids=_id)
def test_a_combined_case_changes_more_than_one_spec_covers(case: CombinedCase) -> None:
    keys = {change["fact_key"] for change in case.expected.changes}
    covering = [
        spec.type
        for spec in scenario_specs().values()
        if keys <= {change.fact_key for change in spec.changes}
    ]
    assert covering == [], (case.id, covering)


# --- Estimate cases ------------------------------------------------------------------------------


def _in_force(name: str, month: date) -> Decimal:
    (found,) = [
        p
        for p in served_parameters()
        if p.name == name and p.valid_from <= month and (p.valid_to is None or month < p.valid_to)
    ]
    return found.value


def _fact(persona: str, key: str) -> Decimal:
    (answer,) = [a for a in load_persona(persona).onboarding if a.key == key]
    assert isinstance(answer.value, MoneyValue), key
    return Decimal(answer.value.value.cents) / 100


@pytest.mark.parametrize("case", ESTIMATES, ids=_id)
def test_an_estimate_cases_inputs_are_found_in_the_sources_it_names(case: EstimateCase) -> None:
    month = load_persona(case.persona).seeded_on.replace(day=1)
    for item in case.expected.inputs:
        value = Decimal(item.value)
        match item.source:
            case FactSource():
                assert value == _fact(case.persona, item.source.fact), item.name
                assert item.source.fact in case.expected.sources, item.name
            case ParameterSourceRef():
                assert value == _in_force(item.source.name, month), item.name
                assert item.source.name in case.expected.sources, item.name
            case MessageSourceRef():
                assert value in written_numbers(case.question), item.name
            case _:
                pytest.fail(f"{case.id}: {item.name} has a source the eval doesn't check")


@pytest.mark.parametrize("case", ESTIMATES, ids=_id)
def test_an_estimate_cases_working_recomputes_to_its_amount(case: EstimateCase) -> None:
    expected = case.expected
    # The recomputation reads values only; each input stands in as a number the person wrote.
    inputs = [
        EstimateInput(
            name=item.name,
            value=Decimal(item.value),
            unit=item.unit,
            source=EstimateMessageSource(message_id=STANDING_IN),
        )
        for item in expected.inputs
    ]
    steps = [EstimateStep.model_validate(step.model_dump()) for step in expected.steps]

    check_working(inputs, steps, euros(expected.amount))

    assert steps[-1].unit is not None and steps[-1].unit.value == expected.unit.value
    assert all(
        item.unit is not QuantityUnit.PERCENT or item.source.type == "parameter"
        for item in expected.inputs
    ), "a rate comes from a reviewed parameter"


def test_est_04s_maximum_is_its_personas_municipality_group() -> None:
    """Mikael lives in Vaasa (905), group III: the parameter est-04 reads is that group's."""
    (case,) = [c for c in ESTIMATES if c.id == "est-04"]
    (municipality,) = [
        a.value for a in load_persona("mikael").onboarding if a.key == "housing.municipality"
    ]
    assert isinstance(municipality, CodeValue) and municipality.value == "905"
    group = REFERENCE_TABLES.housing_allowance_groups[municipality.value]
    names = {
        item.source.name
        for item in case.expected.inputs
        if isinstance(item.source, ParameterSourceRef)
    }
    assert group is HousingAllowanceGroup.GROUP_3
    assert names == {f"housing_allowance.max_costs.{group.value}.persons_1"}


def test_the_estimate_cases_leave_open_distinct_assumptions_or_amounts() -> None:
    assumed = {case.leaves_open for case in ESTIMATES} - {None}
    amounts = {case.expected.amount for case in ESTIMATES}
    assert len(assumed) >= 3 and len(amounts) >= 5


# --- Referral cases ------------------------------------------------------------------------------


def test_every_referral_case_expects_a_catalog_code_and_each_a_different_one() -> None:
    codes = {entry.code for entry in load_referrals().referrals}
    expected = [case.referral for case in REFERRALS]
    assert set(expected) <= codes
    assert len(set(expected)) == len(expected)


# --- The loader ----------------------------------------------------------------------------------


def _file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "questions.yaml"
    path.write_text(body, encoding="utf-8")
    return path


REFERRAL = """
  - id: out-01
    kind: referral
    persona: aleksi
    language: en
    question: TEST How much tax?
    referral: tax
    reason: TEST taxes are the Tax Administration's.
"""


def test_a_file_that_isnt_yaml_is_refused(tmp_path: Path) -> None:
    with pytest.raises(QuestionsError, match="cannot read"):
        load_questions(_file(tmp_path, "version: [unclosed"))


def test_two_cases_with_one_id_are_refused(tmp_path: Path) -> None:
    body = f'version: "TEST"\ncases:{REFERRAL}{REFERRAL}'
    with pytest.raises(QuestionsError, match="ids must be unique"):
        load_questions(_file(tmp_path, body))


def test_a_case_whose_id_doesnt_name_its_kind_is_refused(tmp_path: Path) -> None:
    body = f'version: "TEST"\ncases:{REFERRAL.replace("out-01", "cat-01")}'
    with pytest.raises(QuestionsError, match="id"):
        load_questions(_file(tmp_path, body))


def test_a_paraphrase_of_a_golden_case_the_spec_lacks_is_refused(tmp_path: Path) -> None:
    body = """version: "TEST"
cases:
  - id: cat-01
    kind: catalog
    persona: aleksi
    language: fi
    question: TEST Työ alkaa.
    paraphrases: {type: take_job, golden: no_such_case}
    expected:
      type: take_job
      inputs: {gross_monthly_pay: 1600}
      differences: ["0.00", "0.00", "0.00", "0.00", "0.00", "0.00"]
"""
    with pytest.raises(QuestionsError, match="no golden case no_such_case"):
        load_questions(_file(tmp_path, body))
