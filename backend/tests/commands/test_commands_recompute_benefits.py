"""recompute_benefits and the job that runs it after the fact, review and extraction commands
(ADR-0028 "Benefit status", "Reproduction check" and "Recomputation"; D13, D14, D20; task 6.7).

The rules read the reviewed parameters of `corpus/parameters.yaml` (D12, `seed_rule_parameters`).
The job is called directly (`run_recompute_benefits`); the Procrastinate wiring is tested at the
end, as for the cross-check. Values are TEST values.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_events,
    read_facts,
    read_findings,
    register,
    seed_decision,
    seed_document,
    seed_fact,
    seed_review,
    user_key,
)
from procrastinate.testing import InMemoryConnector
from sqlalchemy import text

from corpus_support import seed_rule_parameters
from raindeer.commands._benefits import RECOMPUTE_JOB, RECOMPUTE_TASK
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandServices,
    DeferredJob,
    InMemoryJobQueue,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.config import Settings
from raindeer.db.repositories import BenefitRepository
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    CalculationDiffersPayload,
    FindingKind,
    PossibleEntitlementPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DocumentType
from raindeer.domain.models import Benefit, Decision, Fact, Finding
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    BenefitStatus,
    DocumentStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.domain.values import (
    CodeValue,
    DatePeriod,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
)
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.assess import StoredAssessment
from raindeer.engines.rules.trace import ReasonCode
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.security.crypto import FieldCipher
from raindeer.worker.app import create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.tasks import SERVICES, run_recompute_benefits

HA = BenefitCode.HOUSING_ALLOWANCE
YT = BenefitCode.YLEISTUKI
TT = BenefitCode.TOIMEENTULOTUKI
DIFFERS = FindingKind.CALCULATION_DIFFERS
POSSIBLE = FindingKind.POSSIBLE_ENTITLEMENT
SEPTEMBER = date(2026, 9, 1)
GOLDEN = load_golden(GOLDEN_DIR)


# --- Support ----------------------------------------------------------------------------------


@pytest.fixture
async def parameters(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)


def _jobs(services: CommandServices) -> list[DeferredJob]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return [job for job in services.jobs.jobs if job.task == RECOMPUTE_TASK]


def _recompute_job(user_id: UUID) -> DeferredJob:
    return DeferredJob(RECOMPUTE_TASK, {"user_id": str(user_id)}, f"{RECOMPUTE_TASK}:{user_id}")


async def _benefits(services: CommandServices, user_id: UUID) -> dict[BenefitCode, Benefit]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        rows = await BenefitRepository(session, cipher).list()
    by_code = {b.benefit_code: b for b in rows}
    assert len(by_code) == len(rows), "one row per benefit"
    return by_code


async def _findings(services: CommandServices, user_id: UUID, kind: FindingKind) -> list[Finding]:
    return [f for f in await read_findings(services, user_id) if f.kind is kind]


async def _user(services: CommandServices, user_id: UUID, name: str, input: dict[str, Any]) -> None:
    await dispatch(
        services, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=new_id()
    )


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents}}


def _cents(amount: str) -> Money:
    return Money(cents=round(float(amount) * 100))


async def _fact(services: CommandServices, user_id: UUID, key: str, value: FactValue) -> Fact:
    return await seed_fact(services, user_id, FactStatus.CONFIRMED, key=key, value=value)


async def _home(services: CommandServices, user_id: UUID, *, adults: int = 1) -> Fact:
    """One adult renting in Tampere for 780 EUR with 25 EUR utilities; returns the adults fact."""
    found = await _fact(services, user_id, "household.adults", IntegerValue(value=adults))
    await _fact(services, user_id, "household.children", IntegerValue(value=0))
    await _fact(services, user_id, "housing.rent_monthly", MoneyValue(value=_cents("780")))
    await _fact(services, user_id, "housing.utilities_monthly", MoneyValue(value=_cents("25")))
    await _fact(services, user_id, "housing.municipality", CodeValue(value="837"))
    return found


async def _wages(services: CommandServices, user_id: UUID, amount: str) -> Fact:
    return await seed_fact(
        services,
        user_id,
        FactStatus.CONFIRMED,
        key="income.earned_monthly_gross",
        value=MoneyValue(value=_cents(amount)),
        valid_from=SEPTEMBER,
        valid_to=date(2026, 9, 30),
    )


async def _housing_decision(
    services: CommandServices, user_id: UUID, amount: str, basis: str = "1650"
) -> Decision:
    return await seed_decision(
        services,
        user_id,
        period=DatePeriod(start=SEPTEMBER, end=date(2027, 4, 30)),
        amount=_cents(amount),
        income_basis_monthly=_cents(basis),
    )


def _payload(finding: Finding) -> CalculationDiffersPayload:
    assert isinstance(finding.payload, CalculationDiffersPayload)
    return finding.payload


async def _set_parameter(services: CommandServices, name: str, value: str) -> None:
    """A reviewed parameter's value changed in place (TEST): the rules read it on the next run."""
    async with services.session_factory() as session, session.begin():
        await session.execute(
            text("UPDATE parameters SET value = :value WHERE name = :name"),
            {"value": Decimal(value), "name": name},
        )


# --- Aleksi's seeded case file (task 6.6) -----------------------------------------------------


@pytest.mark.usefixtures("parameters")
async def test_aleksis_benefits_and_the_housing_allowance_letter_that_doesnt_follow(
    services: CommandServices,
) -> None:
    persona = load_persona("aleksi")
    user_id = await seed_persona(services, persona, f"TEST-{new_id()}")
    # The seed for the agents' tests leaves benefits alone (D18).
    assert await _benefits(services, user_id) == {}
    services.clock.value = datetime(2026, 10, 4, 9, tzinfo=UTC)  # type: ignore[attr-defined]

    await run_recompute_benefits(services, user_id)

    benefits = await _benefits(services, user_id)
    assert set(benefits) == {YT, HA, TT}
    housing, yleistuki, assistance = benefits[HA], benefits[YT], benefits[TT]
    assert (housing.status, housing.amount_monthly) == (BenefitStatus.PAID, _cents("412.00"))
    # 37,21 EUR a day x 21,5 (D14).
    assert (yleistuki.status, yleistuki.amount_monthly) == (BenefitStatus.PAID, _cents("800.02"))
    assert (assistance.status, assistance.amount_monthly) == (BenefitStatus.NOT_RELEVANT, None)
    for code, benefit in benefits.items():
        assert benefit.rules_version == RULES_VERSION
        assert benefit.trace is not None
        stored = StoredAssessment.model_validate(benefit.trace)
        assert stored.assessment.benefit is code
        assert stored.assessment.status is benefit.status
        assert stored.assessment.trace.month == date(2026, 10, 1)
        assert stored.assessment.trace.steps, code
        assert benefit.basis == stored.assessment.basis
    paid_by = StoredAssessment.model_validate(housing.trace).assessment
    assert paid_by.provenance is ProvenanceKind.DOCUMENT
    assert housing.basis[0].type is ObjectType.DECISION
    # The housing allowance row keeps the reproduction of both its decision rows.
    reproduced = StoredAssessment.model_validate(housing.trace).reproductions
    assert [r.month for r in reproduced] == [date(2026, 8, 1), SEPTEMBER]

    # One finding per differing decision row (decision log 6.6); yleistuki reproduces.
    findings = await _findings(services, user_id, DIFFERS)
    payloads = sorted((_payload(f) for f in findings), key=lambda p: p.month)
    assert [(p.month, p.decision_amount, p.calculated_amount) for p in payloads] == [
        (date(2026, 8, 1), _cents("455.00"), _cents("262.50")),
        (SEPTEMBER, _cents("412.00"), Money.zero()),
    ]
    for finding, payload in zip(findings, (_payload(f) for f in findings), strict=True):
        assert (payload.benefit_code, payload.per_day) == (HA, False)
        assert payload.rules_version == RULES_VERSION
        assert finding.related_objects[0] == payload.decision
        assert (finding.status, finding.severity) == (FindingStatus.NEW, Severity.INFO)
        assert (finding.title, finding.body) == (None, None)
    assert {p.decision for p in payloads} == {r.decision for r in reproduced}, (
        "the housing allowance rows only"
    )
    assert await _findings(services, user_id, POSSIBLE) == []
    (event,) = [
        e for e in await read_events(services, user_id) if e.command == "recompute_benefits"
    ]
    assert event.actor_id == RECOMPUTE_JOB


# --- Rows and idempotency ---------------------------------------------------------------------


@pytest.mark.usefixtures("parameters")
async def test_a_second_run_changes_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    await _housing_decision(services, user_id, "412")
    await run_recompute_benefits(services, user_id)
    benefits, findings = await _benefits(services, user_id), await read_findings(services, user_id)
    services.clock.value = datetime(2026, 9, 30, 9, tzinfo=UTC)  # type: ignore[attr-defined]

    await run_recompute_benefits(services, user_id)

    assert await _benefits(services, user_id) == benefits
    assert await read_findings(services, user_id) == findings
    first, second = [e for e in await read_events(services, user_id) if e.actor_id == RECOMPUTE_JOB]
    assert first.result and second.result == ()


@pytest.mark.usefixtures("parameters")
async def test_each_benefit_keeps_one_row_as_the_month_moves_on(services: CommandServices) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    decision = await seed_decision(
        services,
        user_id,
        period=DatePeriod(start=SEPTEMBER, end=date(2026, 9, 30)),
        amount=_cents("300"),
        income_basis_monthly=_cents("800"),
    )
    await run_recompute_benefits(services, user_id)
    september = await _benefits(services, user_id)
    assert september[HA].status is BenefitStatus.PAID
    later = datetime(2026, 10, 2, 9, tzinfo=UTC)
    services.clock.value = later  # type: ignore[attr-defined]

    await run_recompute_benefits(services, user_id)

    october = await _benefits(services, user_id)
    ended = october[HA]
    assert (ended.id, ended.created_at) == (september[HA].id, september[HA].created_at)
    assert (ended.status, ended.amount_monthly, ended.updated_at) == (
        BenefitStatus.ENDED,
        None,
        later,
    )
    assert ended.period == decision.period
    assert ended.basis[0] == ObjectRef(type=ObjectType.DECISION, id=decision.id)


async def test_without_reviewed_parameters_each_row_says_why(services: CommandServices) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")

    await run_recompute_benefits(services, user_id)

    benefits = await _benefits(services, user_id)
    assert set(benefits) == {YT, HA, TT}
    for benefit in benefits.values():
        assert benefit.status is BenefitStatus.NOT_RELEVANT
        stored = StoredAssessment.model_validate(benefit.trace)
        assert stored.assessment.trace.reason is ReasonCode.MISSING_PARAMETER
        assert stored.assessment.missing
    assert await read_findings(services, user_id) == []


# --- calculation_differs over time (the cross-check's rules, ADR-0016) -----------------------


@pytest.mark.usefixtures("parameters")
async def test_a_decision_that_now_follows_from_its_basis_withdraws_the_finding(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    adults = await _home(services, user_id)
    await _wages(services, user_id, "800")
    # Two adults: 0,7 x (652 - 0,5 x (1 650 - 855)) = 178,15 (rent and water above the
    # 652 EUR cap); one adult gives 0.
    decision = await _housing_decision(services, user_id, "178.15")
    await run_recompute_benefits(services, user_id)
    (finding,) = await _findings(services, user_id, DIFFERS)
    assert _payload(finding).calculated_amount == Money.zero()
    assert _payload(finding).decision == ObjectRef(type=ObjectType.DECISION, id=decision.id)

    await _user(
        services,
        user_id,
        "correct_fact",
        {"fact_id": str(adults.id), "value": {"type": "integer", "value": 2}},
    )
    assert _jobs(services) == [_recompute_job(user_id)]
    await run_recompute_benefits(services, user_id)

    (withdrawn,) = await _findings(services, user_id, DIFFERS)
    assert (withdrawn.id, withdrawn.status) == (finding.id, FindingStatus.DISMISSED)


@pytest.mark.usefixtures("parameters")
async def test_a_calculation_still_off_replaces_the_finding(services: CommandServices) -> None:
    user_id = await register(services)
    adults = await _home(services, user_id)
    await _wages(services, user_id, "800")
    await _housing_decision(services, user_id, "412")
    await run_recompute_benefits(services, user_id)

    await _user(
        services,
        user_id,
        "correct_fact",
        {"fact_id": str(adults.id), "value": {"type": "integer", "value": 2}},
    )
    await run_recompute_benefits(services, user_id)

    old, new = await _findings(services, user_id, DIFFERS)
    assert (old.status, new.status) == (FindingStatus.DISMISSED, FindingStatus.NEW)
    assert _payload(old).calculated_amount == Money.zero()
    assert _payload(new).calculated_amount == _cents("178.15")
    # The corrected fact is among the objects the calculation rests on.
    (corrected,) = [
        f
        for f in await read_facts(services, user_id)
        if f.key == "household.adults" and f.status is FactStatus.CONFIRMED
    ]
    assert ObjectRef(type=ObjectType.FACT, id=corrected.id) in new.related_objects


@pytest.mark.usefixtures("parameters")
@pytest.mark.parametrize(
    ("command", "status"),
    [("dismiss_finding", FindingStatus.DISMISSED), ("accept_finding", FindingStatus.ACCEPTED)],
)
async def test_a_difference_the_user_answered_is_not_raised_again(
    services: CommandServices, command: str, status: FindingStatus
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    await _housing_decision(services, user_id, "412")
    await run_recompute_benefits(services, user_id)
    (finding,) = await _findings(services, user_id, DIFFERS)

    await _user(services, user_id, command, {"finding_id": str(finding.id)})
    await run_recompute_benefits(services, user_id)

    (answered,) = await _findings(services, user_id, DIFFERS)
    assert answered.status is status


@pytest.mark.usefixtures("parameters")
async def test_a_new_calculation_on_the_same_objects_updates_the_open_finding(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id, adults=2)
    await _wages(services, user_id, "800")
    await _housing_decision(services, user_id, "412")
    await run_recompute_benefits(services, user_id)
    (finding,) = await _findings(services, user_id, DIFFERS)
    assert _payload(finding).calculated_amount == _cents("178.15")
    later = datetime(2026, 9, 30, 9, tzinfo=UTC)
    services.clock.value = later  # type: ignore[attr-defined]

    # A parameter changes; the decision and the facts don't.
    await _set_parameter(services, "housing_allowance.support_rate", "80")
    await run_recompute_benefits(services, user_id)

    (updated,) = await _findings(services, user_id, DIFFERS)
    assert (updated.id, updated.status, updated.updated_at) == (
        finding.id,
        FindingStatus.NEW,
        later,
    )
    # 0,8 x (652 - 397,50)
    assert _payload(updated).calculated_amount == _cents("203.60")
    assert updated.related_objects == finding.related_objects
    last = [e for e in await read_events(services, user_id) if e.actor_id == RECOMPUTE_JOB][-1]
    assert any(ref.id == finding.id for ref in last.result)


@pytest.mark.usefixtures("parameters")
async def test_a_difference_the_user_dismissed_stays_dismissed_when_the_amount_changes(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id, adults=2)
    await _wages(services, user_id, "800")
    await _housing_decision(services, user_id, "412")
    await run_recompute_benefits(services, user_id)
    (finding,) = await _findings(services, user_id, DIFFERS)
    await _user(services, user_id, "dismiss_finding", {"finding_id": str(finding.id)})

    await _set_parameter(services, "housing_allowance.support_rate", "80")
    await run_recompute_benefits(services, user_id)

    (dismissed,) = await _findings(services, user_id, DIFFERS)
    assert (dismissed.id, dismissed.status) == (finding.id, FindingStatus.DISMISSED)
    assert _payload(dismissed).calculated_amount == _cents("178.15")


# --- possible_entitlement ---------------------------------------------------------------------


@pytest.mark.usefixtures("parameters")
async def test_a_possible_entitlement_is_raised_once_and_withdrawn_when_it_no_longer_holds(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _fact(services, user_id, "situation.main", CodeValue(value="part_time_work"))
    wages = await _wages(services, user_id, "800")

    await run_recompute_benefits(services, user_id)
    await run_recompute_benefits(services, user_id)

    benefits = await _benefits(services, user_id)
    findings = await _findings(services, user_id, POSSIBLE)
    estimates = {
        f.payload.benefit_code: f.payload.estimated_monthly
        for f in findings
        if isinstance(f.payload, PossibleEntitlementPayload)
    }
    assert estimates == {code: benefits[code].amount_monthly for code in (YT, HA, TT)}
    assert estimates[HA] == _cents("299.25")
    for finding in findings:
        assert isinstance(finding.payload, PossibleEntitlementPayload)
        assert finding.payload.rules_version == RULES_VERSION
        assert (finding.status, finding.severity) == (FindingStatus.NEW, Severity.INFO)
        code = finding.payload.benefit_code
        assert benefits[code].status is BenefitStatus.MAYBE_ELIGIBLE
        assert tuple(finding.related_objects) == benefits[code].basis

    await _user(
        services, user_id, "correct_fact", {"fact_id": str(wages.id), "value": _money(300_000)}
    )
    await run_recompute_benefits(services, user_id)

    assert {b.status for b in (await _benefits(services, user_id)).values()} == {
        BenefitStatus.NOT_RELEVANT
    }
    withdrawn = await _findings(services, user_id, POSSIBLE)
    assert [(f.id, f.status) for f in withdrawn] == [
        (f.id, FindingStatus.DISMISSED) for f in findings
    ]


@pytest.mark.usefixtures("parameters")
async def test_a_possible_entitlement_the_user_dismissed_is_not_raised_again(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    await run_recompute_benefits(services, user_id)
    findings = await _findings(services, user_id, POSSIBLE)
    # Without a situation, yleistuki isn't suggested (ADR-0028).
    assert len(findings) == 2

    for finding in findings:
        await _user(services, user_id, "dismiss_finding", {"finding_id": str(finding.id)})
    await run_recompute_benefits(services, user_id)

    assert [f.status for f in await _findings(services, user_id, POSSIBLE)] == [
        FindingStatus.DISMISSED
    ] * 2


@pytest.mark.usefixtures("parameters")
async def test_a_new_estimate_on_the_same_objects_updates_the_open_finding(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    await run_recompute_benefits(services, user_id)
    before = {
        f.payload.benefit_code: f
        for f in await _findings(services, user_id, POSSIBLE)
        if isinstance(f.payload, PossibleEntitlementPayload)
    }
    assert before[HA].payload == PossibleEntitlementPayload(
        benefit_code=HA, estimated_monthly=_cents("299.25"), rules_version=RULES_VERSION
    )

    await _set_parameter(services, "housing_allowance.support_rate", "80")
    await run_recompute_benefits(services, user_id)

    after = {
        f.payload.benefit_code: f
        for f in await _findings(services, user_id, POSSIBLE)
        if isinstance(f.payload, PossibleEntitlementPayload)
    }
    assert {c: (f.id, f.status) for c, f in after.items()} == {
        c: (f.id, FindingStatus.NEW) for c, f in before.items()
    }
    estimate = after[HA].payload
    assert isinstance(estimate, PossibleEntitlementPayload)
    assert estimate.estimated_monthly == (await _benefits(services, user_id))[HA].amount_monthly
    assert estimate.estimated_monthly != _cents("299.25")


# --- Who runs it ------------------------------------------------------------------------------


async def test_a_deleted_user_is_skipped(services: CommandServices) -> None:
    user_id = await register(services)
    await _user(services, user_id, "delete_account", {"confirm": True})

    await run_recompute_benefits(services, user_id)


@pytest.mark.parametrize("actor", ["user", "agent"])
async def test_only_the_system_recomputes(services: CommandServices, actor: str) -> None:
    user_id = await register(services)
    caller = Actor.user(user_id) if actor == "user" else Actor.agent("test_agent")

    with pytest.raises(ActorNotPermittedError):
        await dispatch(
            services,
            "recompute_benefits",
            {},
            actor=caller,
            user_id=user_id,
            idempotency_key=new_id(),
        )


# --- What asks for the job --------------------------------------------------------------------


@pytest.mark.parametrize("command", ["confirm_fact", "correct_fact", "dismiss_fact"])
async def test_a_fact_command_queues_the_job_after_commit(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    rent = await seed_fact(services, user_id)
    input: dict[str, Any] = {"fact_id": str(rent.id)}
    if command == "correct_fact":
        input["value"] = _money(80_000)

    await _user(services, user_id, command, input)

    assert _jobs(services) == [_recompute_job(user_id)]


async def test_a_failed_fact_command_queues_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    done = await seed_fact(services, user_id, FactStatus.DISMISSED)

    with pytest.raises(TransitionNotAllowedError):
        await _user(services, user_id, "confirm_fact", {"fact_id": str(done.id)})

    assert _jobs(services) == []


async def test_a_review_of_a_decision_alone_queues_the_job(services: CommandServices) -> None:
    user_id = await register(services)
    golden = GOLDEN["aleksi-yleistuki"]
    assert golden.type is DocumentType.KELA_DECISION and golden.extraction is not None
    seeded = await seed_review(services, user_id, golden.type, golden.extraction, issues=())
    assert seeded.facts == []
    review = {
        "document_id": str(seeded.document.id),
        "decisions": [{"decision_id": str(d.id), "action": "confirm"} for d in seeded.decisions],
    }

    await _user(services, user_id, "review_document", review)

    assert _jobs(services) == [_recompute_job(user_id)]


async def test_recording_an_extraction_queues_the_job(services: CommandServices) -> None:
    user_id = await register(services)
    document = await seed_document(services, user_id, DocumentStatus.PARSING)
    golden = GOLDEN["aleksi-yleistuki"]
    assert golden.extraction is not None
    input = {
        "document_id": str(document.id),
        "document_type": DocumentType.KELA_DECISION.value,
        "payload": golden.extraction,
        "issues": [],
        "model_alias": "raindeer-extract",
        "prompt_version": "extract_kela_decision/v1",
        "parse_path": "text_layer",
    }

    await dispatch(
        services,
        "record_extraction",
        input,
        actor=Actor.system("intake"),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    assert _jobs(services) == [_recompute_job(user_id)]


@pytest.mark.usefixtures("parameters")
async def test_the_worker_runs_the_queued_job(services: CommandServices) -> None:
    user_id = await register(services)
    await _home(services, user_id)
    await _wages(services, user_id, "800")
    job = _recompute_job(user_id)
    # Building the app doesn't connect; the in-memory connector replaces Postgres.
    app = create_worker_app(Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/x"))
    connector = InMemoryConnector()

    with app.replace_connector(connector):
        queue = ProcrastinateJobQueue(app)
        await queue.defer(job.task, job.args, lock=job.lock)
        # While that job waits, a second request adds nothing.
        await queue.defer(job.task, job.args, lock=job.lock)
        assert len(connector.jobs) == 1
        await app.run_worker_async(
            wait=False, install_signal_handlers=False, additional_context={SERVICES: services}
        )

    # The worker also runs the periodic heartbeat.
    statuses = [j["status"] for j in connector.jobs.values() if j["task_name"] == job.task]
    assert statuses == ["succeeded"]
    assert set(await _benefits(services, user_id)) == {YT, HA, TT}


def test_the_job_runs_on_demand_only_and_is_retried() -> None:
    # A run that fails for good waits for the next change to the case file.
    app = create_worker_app(Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/x"))

    task = app.tasks[RECOMPUTE_TASK]
    periodic = app.periodic_registry.periodic_tasks.values()
    assert RECOMPUTE_TASK not in [p.task.name for p in periodic]
    assert task.retry_strategy is not None
    assert task.retry_strategy.max_attempts == 4
