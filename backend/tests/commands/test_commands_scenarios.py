"""save_scenario and confirm_life_event (ADR-0029, D18, D21; task 6.11).

`save_scenario` checks the inputs against the type's catalog spec, computes six months from the
current month with the scenario engine and stores inputs and result (encrypted) as a snapshot.
`confirm_life_event` turns a saved scenario's changes into confirmed facts told by the user: a
periodic fact (income) per month, superseding that month's confirmed one, and for a job of a set
duration the month after with the income from before; any other fact as an onboarding answer,
so only once its month has started (owner, task 6.11 review). A result with a change starting
in a past month is refused as out of date. Then the recomputation (and, for income, the
cross-check) is queued. Neither is an agent's (D18). The fixed clock is 29.9.2026, so the
current month is September 2026. TEST values, synthetic households.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_events,
    read_facts,
    register,
    seed_fact,
    user_key,
)
from sqlalchemy import text

from corpus_support import seed_rule_parameters
from raindeer.agents.tools import CORPUS_TOOLS, READ_TOOLS, command_tools
from raindeer.commands import registry
from raindeer.commands._benefits import RECOMPUTE_TASK
from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    AgentMode,
    CommandResult,
    CommandServices,
    InMemoryJobQueue,
    InvalidInputError,
    LifeEventNotStartedError,
    ObjectNotFoundError,
    StaleScenarioError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.db.repositories import BenefitRepository, ScenarioRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.models import Benefit, Fact, Scenario
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, ScenarioStatus
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.case_inputs import CaseFile, month_inputs
from raindeer.engines.scenarios import ScenarioResult
from raindeer.security.crypto import FieldCipher
from raindeer.worker.tasks import run_recompute_benefits

SEPTEMBER = date(2026, 9, 1)
OCTOBER = date(2026, 10, 1)
NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)
HA = BenefitCode.HOUSING_ALLOWANCE
EARNED = "income.earned_monthly_gross"
SITUATION = "situation.main"


# --- Support ----------------------------------------------------------------------------------


@pytest.fixture
async def parameters(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)


def _cents(euros: int) -> dict[str, Any]:
    return {"cents": euros * 100}


async def _fact(
    services: CommandServices, user_id: UUID, key: str, value: Any, **fields: Any
) -> Fact:
    return await seed_fact(services, user_id, FactStatus.CONFIRMED, key=key, value=value, **fields)


async def _home(services: CommandServices, user_id: UUID) -> dict[str, Fact]:
    """One adult renting in Tampere for 780 EUR with 25 EUR utilities, unemployed, with 800 EUR
    of September wages; the facts by key."""
    facts = {
        "household.adults": IntegerValue(value=1),
        "household.children": IntegerValue(value=0),
        "housing.rent_monthly": MoneyValue(value=Money(cents=78_000)),
        "housing.utilities_monthly": MoneyValue(value=Money(cents=2_500)),
        "housing.municipality": CodeValue(value="837"),
        SITUATION: CodeValue(value="unemployed"),
    }
    seeded = {key: await _fact(services, user_id, key, value) for key, value in facts.items()}
    seeded[EARNED] = await _wages(services, user_id, SEPTEMBER, 80_000)
    return seeded


async def _wages(services: CommandServices, user_id: UUID, month: date, cents: int) -> Fact:
    last = date(month.year, month.month + 1, 1) if month.month < 12 else date(month.year + 1, 1, 1)
    return await _fact(
        services,
        user_id,
        EARNED,
        MoneyValue(value=Money(cents=cents)),
        valid_from=month,
        valid_to=date.fromordinal(last.toordinal() - 1),
    )


async def _run(
    services: CommandServices,
    user_id: UUID,
    name: str,
    input: dict[str, Any],
    actor: Actor | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        name,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def _save(
    services: CommandServices, user_id: UUID, type: ScenarioType, inputs: dict[str, Any]
) -> UUID:
    result = await _run(services, user_id, "save_scenario", {"type": type, "inputs": inputs})
    (ref,) = result.objects
    assert (ref.type, ref.status) == (ObjectType.SCENARIO, "saved")
    return ref.id


async def _confirm(services: CommandServices, user_id: UUID, scenario_id: UUID) -> CommandResult:
    return await _run(services, user_id, "confirm_life_event", {"scenario_id": str(scenario_id)})


async def _scenarios(services: CommandServices, user_id: UUID) -> list[Scenario]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await ScenarioRepository(session, cipher).list()


async def _scenario(services: CommandServices, user_id: UUID, scenario_id: UUID) -> Scenario:
    (found,) = [s for s in await _scenarios(services, user_id) if s.id == scenario_id]
    return found


async def _benefits(services: CommandServices, user_id: UUID) -> dict[BenefitCode, Benefit]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return {b.benefit_code: b for b in await BenefitRepository(session, cipher).list()}


def _tasks(services: CommandServices) -> list[str]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return [job.task for job in services.jobs.jobs]


def _open(facts: list[Fact], key: str) -> list[Fact]:
    """The key's confirmed facts, by start."""
    found = [f for f in facts if f.key == key and f.status is FactStatus.CONFIRMED]
    return sorted(found, key=lambda f: (f.valid_from or date.min, f.id))


async def _case(services: CommandServices, user_id: UUID) -> CaseFile:
    facts = [f for f in await read_facts(services, user_id) if f.status is FactStatus.CONFIRMED]
    return CaseFile(facts=tuple(facts))


TAKE_JOB = {
    "gross_monthly_pay": _cents(1600),
    "work_time": "full_time",
    "start_month": "2026-10-01",
    "duration": "three_months",
    "replaces_current_job": True,
}


# --- save_scenario ----------------------------------------------------------------------------


@pytest.mark.usefixtures("parameters")
async def test_saving_stores_the_inputs_and_the_result_as_computed(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)

    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, TAKE_JOB)

    scenario = await _scenario(services, user_id, scenario_id)
    assert (scenario.type, scenario.status) == (ScenarioType.TAKE_JOB, ScenarioStatus.SAVED)
    assert scenario.rules_version == RULES_VERSION
    assert scenario.inputs["start_month"] == "2026-10-01"
    assert scenario.inputs["gross_monthly_pay"] == {"cents": 160_000, "currency": "EUR"}
    assert scenario.inputs["replaces_current_job"] is True
    assert scenario.results is not None
    result = ScenarioResult.model_validate(scenario.results)
    assert (result.type, result.current_month) == (ScenarioType.TAKE_JOB, SEPTEMBER)
    assert [m.month for m in result.months][:2] == [SEPTEMBER, OCTOBER]
    assert len(result.months) == 6
    # September keeps its wages; October to December are the job's.
    assert result.months[0].scenario_wages == Money(cents=80_000)
    assert [m.scenario_wages for m in result.months[1:4]] == [Money(cents=160_000)] * 3
    assert [(c.fact_key, c.first_month, c.months) for c in result.changes] == [
        (EARNED, OCTOBER, 3),
        (SITUATION, OCTOBER, None),
    ]
    # The amounts come from the rules: a housing allowance on each side, every month.
    assert all(m.benefit(HA).baseline.amount is not None for m in result.months)
    events = [e for e in await read_events(services, user_id) if e.command == "save_scenario"]
    assert [e.result for e in events] == [
        (ResultRef(type=ObjectType.SCENARIO, id=scenario_id, status="saved"),)
    ]
    # Saving changes no fact: nothing to recompute.
    assert _tasks(services) == []


async def test_a_scenario_is_saved_without_facts_with_the_rules_reasons(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    scenario_id = await _save(
        services, user_id, ScenarioType.JOB_ENDS, {"last_pay_month": "2026-09-01"}
    )

    result = ScenarioResult.model_validate(
        (await _scenario(services, user_id, scenario_id)).results
    )
    side = result.months[0].benefit(HA).baseline
    assert (side.amount, side.reason) == (None, "missing_fact")


@pytest.mark.parametrize(
    ("name", "inputs"),
    [
        ("gross_monthly_pay", TAKE_JOB | {"gross_monthly_pay": {"cents": 0}}),
        # Euros as a bare number: money is sent in cents, like every amount of the API.
        ("gross_monthly_pay", TAKE_JOB | {"gross_monthly_pay": 1600}),
        ("start_month", TAKE_JOB | {"start_month": "2027-01-01"}),
        ("start_month", TAKE_JOB | {"start_month": "2026-08-01"}),
        ("start_month", TAKE_JOB | {"start_month": "2026-10-15"}),
        ("start_month", TAKE_JOB | {"start_month": "TEST October"}),
        ("work_time", TAKE_JOB | {"work_time": "night_shift"}),
        ("replaces_current_job", TAKE_JOB | {"replaces_current_job": "yes"}),
        ("bonus", TAKE_JOB | {"bonus": True}),
        ("duration", {k: v for k, v in TAKE_JOB.items() if k != "duration"}),
    ],
)
async def test_inputs_outside_the_spec_are_refused_naming_the_input(
    services: CommandServices, name: str, inputs: dict[str, Any]
) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError) as refused:
        await _save(services, user_id, ScenarioType.TAKE_JOB, inputs)

    assert refused.value.errors == [{"loc": ["inputs", name], "type": "scenario_input"}]
    assert await _scenarios(services, user_id) == []
    assert [e.command for e in await read_events(services, user_id)] == ["register_user"]


async def test_a_municipality_outside_the_reference_tables_is_refused(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    move = {
        "moves": True,
        "from_month": "2026-10-01",
        "rent": _cents(950),
        "utilities": _cents(0),
        "municipality": "999",
    }

    with pytest.raises(InvalidInputError) as refused:
        await _save(services, user_id, ScenarioType.MOVE_OR_RENT_CHANGE, move)

    assert refused.value.errors == [{"loc": ["inputs", "municipality"], "type": "scenario_input"}]


# --- confirm_life_event -----------------------------------------------------------------------

# A job replacing the current one from this month: its situation can be confirmed now.
JOB_NOW = TAKE_JOB | {"start_month": "2026-09-01"}


@pytest.mark.usefixtures("parameters")
async def test_confirming_a_household_change_creates_its_facts_and_the_benefits_follow(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)
    home = await _home(services, user_id)
    change = {"from_month": "2026-09-01", "adults": 1, "children": 1, "others_income": _cents(0)}
    scenario_id = await _save(services, user_id, ScenarioType.HOUSEHOLD_CHANGE, change)

    result = await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    created = {f.key: f for f in facts if f.origin_event_id == result.event_id}
    assert set(created) == {
        "household.adults",
        "household.children",
        "household.others_income_monthly_gross",
    }
    # As onboarding answers: confirmed, told by the user, replacing the key's fact (ADR-0008).
    for fact in created.values():
        assert fact.status is FactStatus.CONFIRMED
        assert fact.source_type is ProvenanceKind.USER
        assert (fact.valid_from, fact.valid_to) == (None, None)
    assert created["household.children"].value == IntegerValue(value=1)
    assert created["household.others_income_monthly_gross"].value == MoneyValue(value=Money.zero())
    children = home["household.children"]
    assert created["household.children"].supersedes_id == children.id
    (replaced,) = [f for f in facts if f.id == children.id]
    assert (replaced.status, replaced.valid_to) == (FactStatus.SUPERSEDED, date(2026, 9, 29))
    assert [f.id for f in _open(facts, "household.children")] == [created["household.children"].id]
    assert created["household.others_income_monthly_gross"].supersedes_id is None
    scenario = await _scenario(services, user_id, scenario_id)
    assert scenario.status is ScenarioStatus.CONFIRMED
    assert ResultRef(type=ObjectType.SCENARIO, id=scenario_id, status="confirmed") in (
        result.objects
    )
    assert recomputations == [user_id]
    # Household facts aren't income: no cross-check.
    assert CROSSCHECK_TASK not in _tasks(services)
    events = [e.command for e in await read_events(services, user_id)]
    assert events.count("confirm_life_event") == 1

    await run_recompute_benefits(services, user_id)

    # The benefits are computed from the new facts: the housing allowance rests on the child.
    housing = (await _benefits(services, user_id))[HA]
    assert housing.amount_monthly is not None and housing.amount_monthly > Money.zero()
    assert ObjectRef(type=ObjectType.FACT, id=created["household.children"].id) in housing.basis
    assert ObjectRef(type=ObjectType.FACT, id=children.id) not in housing.basis


MOVE = {
    "moves": True,
    "from_month": "2026-11-01",
    "rent": _cents(950),
    "utilities": _cents(0),
    "municipality": "091",
}


@pytest.mark.usefixtures("parameters")
async def test_a_move_from_a_later_month_is_confirmed_once_it_starts(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    home = await _home(services, user_id)
    early = await _save(services, user_id, ScenarioType.MOVE_OR_RENT_CHANGE, MOVE)
    facts = await read_facts(services, user_id)

    # Owner, task 6.11 review: a change of a fact that isn't monthly is confirmed from its month.
    with pytest.raises(LifeEventNotStartedError) as refused:
        await _confirm(services, user_id, early)

    assert refused.value.code == "not_started"
    assert await read_facts(services, user_id) == facts
    assert (await _scenario(services, user_id, early)).status is ScenarioStatus.SAVED
    assert _tasks(services) == []

    # In November the move has started: the scenario saved in September is confirmed as it is.
    services.clock.value = datetime(2026, 11, 2, 9, tzinfo=UTC)  # type: ignore[attr-defined]

    await _confirm(services, user_id, early)

    facts = await read_facts(services, user_id)
    (rent,) = _open(facts, "housing.rent_monthly")
    assert (rent.value, rent.supersedes_id) == (
        MoneyValue(value=Money(cents=95_000)),
        home["housing.rent_monthly"].id,
    )
    # The user corrects the rent: nothing else of the home is lost.
    await _run(
        services,
        user_id,
        "correct_fact",
        {"fact_id": str(rent.id), "value": {"type": "money", "value": {"cents": 96_000}}},
    )
    inputs = month_inputs(await _case(services, user_id), NOVEMBER)
    assert (inputs.rent.value, inputs.utilities.value, inputs.municipality.value) == (
        Money(cents=96_000),
        Money.zero(),
        "091",
    )
    assert (inputs.adults.value, inputs.children.value) == (1, 0)


@pytest.mark.usefixtures("parameters")
async def test_a_job_sets_its_months_and_the_month_after_gets_the_income_from_before(
    services: CommandServices,
) -> None:
    # Aleksi-like: September's wages 812,50 and other income 597,60.
    user_id = await register(services)
    home = await _home(services, user_id)
    september = await _wages(services, user_id, SEPTEMBER, 81_250)
    october = await _wages(services, user_id, OCTOBER, 70_000)
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)

    result = await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    created = sorted(
        (f for f in facts if f.origin_event_id == result.event_id and f.key == EARNED),
        key=lambda f: f.valid_from or date.min,
    )
    assert [(f.valid_from, f.valid_to) for f in created] == [
        (SEPTEMBER, date(2026, 9, 30)),
        (OCTOBER, date(2026, 10, 31)),
        (NOVEMBER, date(2026, 11, 30)),
        (DECEMBER, date(2026, 12, 31)),
    ]
    # December gets what the rules read for it before the job: October's 700 carried forward.
    assert [f.value for f in created] == [MoneyValue(value=Money(cents=160_000))] * 3 + [
        MoneyValue(value=Money(cents=70_000))
    ]
    assert {(f.status, f.source_type) for f in created} == {
        (FactStatus.CONFIRMED, ProvenanceKind.USER)
    }
    # The months' earlier confirmed income is superseded.
    superseded = {f.id for f in facts if f.status is FactStatus.SUPERSEDED}
    assert {home[EARNED].id, september.id, october.id} <= superseded
    assert created[1].supersedes_id == october.id
    assert created[2].supersedes_id is None
    # After the job, the rules read the income from before it, not the job's pay.
    case = await _case(services, user_id)
    for month in (DECEMBER, date(2027, 1, 1)):
        wages = [c.amount for c in month_inputs(case, month).income if c.kind == "wages"]
        assert wages == [Money(cents=70_000)], month
    # The job replaces the current one: full-time work, replacing the situation now.
    (situation,) = _open(facts, SITUATION)
    assert situation.value == CodeValue(value="full_time_work")
    assert situation.supersedes_id == home[SITUATION].id
    # Income changed: the cross-check runs too (ADR-0016).
    assert set(_tasks(services)) == {RECOMPUTE_TASK, CROSSCHECK_TASK}


@pytest.mark.usefixtures("parameters")
async def test_the_month_after_a_job_keeps_its_own_confirmed_income(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    december = await _wages(services, user_id, DECEMBER, 50_000)
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)

    result = await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    created = [f for f in facts if f.origin_event_id == result.event_id and f.key == EARNED]
    assert sorted(f.valid_from or date.min for f in created) == [SEPTEMBER, OCTOBER, NOVEMBER]
    (kept,) = [f for f in facts if f.id == december.id]
    assert (kept.status, kept.value) == (
        FactStatus.CONFIRMED,
        MoneyValue(value=Money(cents=50_000)),
    )


@pytest.mark.usefixtures("parameters")
async def test_without_earlier_income_nothing_is_written_for_the_month_after_a_job(
    services: CommandServices,
) -> None:
    # Nothing to give back: the job's pay is carried forward after it, as the rules carry any
    # latest income (D17).
    user_id = await register(services)
    home = await _home(services, user_id)
    async with services.session_factory() as session, session.begin():
        await session.execute(text("DELETE FROM facts WHERE id = :id"), {"id": home[EARNED].id})
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)

    result = await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    created = [f for f in facts if f.origin_event_id == result.event_id and f.key == EARNED]
    assert sorted(f.valid_from or date.min for f in created) == [SEPTEMBER, OCTOBER, NOVEMBER]


@pytest.mark.usefixtures("parameters")
async def test_a_pending_proposed_income_of_a_month_the_job_covers_is_left_to_its_review(
    services: CommandServices,
) -> None:
    # A document's proposed income supersedes a life event's once reviewed, not the reverse.
    user_id = await register(services)
    await _home(services, user_id)
    payslip = await seed_fact(
        services,
        user_id,
        key=EARNED,
        value=MoneyValue(value=Money(cents=90_000)),
        valid_from=OCTOBER,
        valid_to=date(2026, 10, 31),
        source_type=ProvenanceKind.DOCUMENT,
        source_id=new_id(),
    )
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)

    await _confirm(services, user_id, scenario_id)

    (after,) = [f for f in await read_facts(services, user_id) if f.id == payslip.id]
    assert after.status is FactStatus.PROPOSED


@pytest.mark.usefixtures("parameters")
async def test_a_job_beside_the_current_one_adds_to_the_income_the_rules_carry_forward(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    home = await _home(services, user_id)
    beside = TAKE_JOB | {
        "gross_monthly_pay": _cents(500),
        "work_time": "part_time",
        "duration": "one_month",
        "replaces_current_job": False,
    }
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, beside)

    # Only monthly income changes: it can be confirmed for a later month.
    result = await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    created = sorted(
        (f for f in facts if f.origin_event_id == result.event_id),
        key=lambda f: f.valid_from or date.min,
    )
    # September's 800 EUR carried into October, plus the second job's 500 EUR; November gets
    # the 800 EUR back.
    assert [(f.key, f.valid_from, f.value) for f in created] == [
        (EARNED, OCTOBER, MoneyValue(value=Money(cents=130_000))),
        (EARNED, NOVEMBER, MoneyValue(value=Money(cents=80_000))),
    ]
    # The main situation stays.
    assert [f.id for f in _open(facts, SITUATION)] == [home[SITUATION].id]


@pytest.mark.usefixtures("parameters")
async def test_a_job_until_further_notice_sets_six_months_of_income(
    services: CommandServices,
) -> None:
    # D21: "until further notice" confirms the six months shown, here beyond the six months
    # computed from September, and no month after them.
    user_id = await register(services)
    await _home(services, user_id)
    lasting = TAKE_JOB | {
        "start_month": "2026-12-01",
        "duration": "until_further_notice",
        "replaces_current_job": False,
    }
    job = await _save(services, user_id, ScenarioType.TAKE_JOB, lasting)

    await _confirm(services, user_id, job)

    earned = _open(await read_facts(services, user_id), EARNED)
    assert [f.valid_from for f in earned] == [SEPTEMBER, DECEMBER] + [
        date(2027, m, 1) for m in range(1, 6)
    ]
    assert {f.value for f in earned[1:]} == {MoneyValue(value=Money(cents=240_000))}


@pytest.mark.usefixtures("parameters")
async def test_a_job_ending_is_confirmed_once_unemployment_starts(
    services: CommandServices,
) -> None:
    # The last pay month is September: unemployment and the zero income start in October.
    user_id = await register(services)
    home = await _home(services, user_id)
    scenario_id = await _save(
        services, user_id, ScenarioType.JOB_ENDS, {"last_pay_month": "2026-09-01"}
    )

    with pytest.raises(LifeEventNotStartedError):
        await _confirm(services, user_id, scenario_id)

    services.clock.value = datetime(2026, 10, 1, 8, tzinfo=UTC)  # type: ignore[attr-defined]
    await _confirm(services, user_id, scenario_id)

    facts = await read_facts(services, user_id)
    earned = _open(facts, EARNED)
    assert [f.valid_from for f in earned] == [SEPTEMBER] + [
        date(2026 + (m > 12), (m - 1) % 12 + 1, 1) for m in range(10, 16)
    ]
    assert {f.value for f in earned[1:]} == {MoneyValue(value=Money.zero())}
    (situation,) = _open(facts, SITUATION)
    assert (situation.value, situation.supersedes_id) == (
        CodeValue(value="unemployed"),
        home[SITUATION].id,
    )


@pytest.mark.usefixtures("parameters")
async def test_a_result_whose_change_starts_in_a_past_month_is_refused_as_out_of_date(
    services: CommandServices,
) -> None:
    # Saved in September for a job from September; in October, confirming would write facts for
    # a past month: preview and save again.
    user_id = await register(services)
    await _home(services, user_id)
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)
    facts = await read_facts(services, user_id)
    services.clock.value = datetime(2026, 10, 1, 8, tzinfo=UTC)  # type: ignore[attr-defined]

    with pytest.raises(StaleScenarioError) as refused:
        await _confirm(services, user_id, scenario_id)

    assert refused.value.code == "stale_result"
    assert await read_facts(services, user_id) == facts
    assert (await _scenario(services, user_id, scenario_id)).status is ScenarioStatus.SAVED


@pytest.mark.usefixtures("parameters")
async def test_a_proposed_fact_of_a_key_is_superseded_as_onboarding_answers_do(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    proposed = await seed_fact(
        services, user_id, key="housing.rent_monthly", value=MoneyValue(value=Money(cents=81_000))
    )
    move = {
        "moves": False,
        "from_month": "2026-09-01",
        "rent": _cents(820),
        "utilities": _cents(25),
        "municipality": "837",
    }
    scenario_id = await _save(services, user_id, ScenarioType.MOVE_OR_RENT_CHANGE, move)

    await _confirm(services, user_id, scenario_id)

    (after,) = [f for f in await read_facts(services, user_id) if f.id == proposed.id]
    assert after.status is FactStatus.SUPERSEDED


@pytest.mark.usefixtures("parameters")
async def test_a_confirmed_scenario_cant_be_confirmed_again(services: CommandServices) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    scenario_id = await _save(services, user_id, ScenarioType.TAKE_JOB, JOB_NOW)
    await _confirm(services, user_id, scenario_id)
    facts = await read_facts(services, user_id)
    assert isinstance(services.jobs, InMemoryJobQueue)
    queued = len(services.jobs.jobs)

    with pytest.raises(TransitionNotAllowedError) as refused:
        await _confirm(services, user_id, scenario_id)

    assert refused.value.code == "invalid_transition"
    assert await read_facts(services, user_id) == facts
    # A refused command queues nothing.
    assert len(services.jobs.jobs) == queued
    events = [e.command for e in await read_events(services, user_id)]
    assert events.count("confirm_life_event") == 1


async def test_an_unknown_scenario_is_not_found(services: CommandServices) -> None:
    user_id = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _confirm(services, user_id, new_id())


# --- Agents (D18) -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "input"),
    [
        ("save_scenario", {"type": "take_job", "inputs": TAKE_JOB}),
        ("confirm_life_event", {"scenario_id": str(new_id())}),
    ],
)
async def test_an_agent_cant_call_either_command(
    services: CommandServices, name: str, input: dict[str, Any]
) -> None:
    user_id = await register(services)
    spec = registry.get(name)
    assert (spec.actors, spec.agent_mode) == (frozenset({ActorKind.USER}), AgentMode.FORBIDDEN)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, user_id, name, input, Actor.agent("test_agent"))

    assert [e.command for e in await read_events(services, user_id)] == ["register_user"]


def test_the_agents_tool_list_is_unchanged(services: CommandServices) -> None:
    # Pinned as it was before phase 6 (D18): the scenario commands are no tools.
    reads = sorted(tool.name for tool in (*READ_TOOLS, *CORPUS_TOOLS))
    commands = sorted(tool.name for tool in command_tools(services))
    assert reads == [
        "expand",
        "get_decision",
        "get_document",
        "get_draft",
        "get_section",
        "list_benefits",
        "list_deadlines",
        "list_drafts",
        "list_facts",
        "search_corpus",
    ]
    assert commands == [
        "add_obligation",
        "answer_onboarding",
        "create_draft",
        "discard_draft",
        "dismiss_deadline",
        "generate_draft_text",
        "track_deadline",
        "update_draft_fields",
    ]
