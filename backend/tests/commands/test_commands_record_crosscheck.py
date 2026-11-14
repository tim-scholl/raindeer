"""record_crosscheck and the job that runs it after reviews and income fact commands (ADR-0016).

The golden documents are built through repositories as `record_extraction` (task 3.11) will
leave them, from their golden extraction payloads; the job is called directly
(`run_crosscheck`), the Procrastinate wiring is tested in tests/test_worker.py. Values are
TEST values.
"""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_decisions,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_decision,
    seed_fact,
    seed_proposal,
    seed_review,
)
from procrastinate.testing import InMemoryConnector

from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandServices,
    DeferredJob,
    InMemoryJobQueue,
    dispatch,
)
from raindeer.config import Settings
from raindeer.domain.findings import FindingKind, IncomeMismatchPayload, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact, Finding
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DecisionStatus, FactStatus, FindingStatus
from raindeer.domain.values import DatePeriod, Money, MoneyValue
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.worker.app import create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.tasks import SERVICES, run_crosscheck

EARNED = "income.earned_monthly_gross"
OTHER = "income.other_monthly"
SEPTEMBER = DatePeriod(start=date(2026, 9, 1), end=date(2026, 9, 30))
GOLDEN = load_golden(GOLDEN_DIR)
# Task 3.3 notes: the order Aleksi's documents arrived in.
ALEKSI = (
    "aleksi-yleistuki",
    "aleksi-payslip-2026-08",
    "aleksi-housing-allowance-revised",
    "aleksi-payslip-2026-09",
    "aleksi-incomes-register",
)
SANNA = ("sanna-housing-allowance", "sanna-incomes-register")


def _jobs(services: CommandServices) -> list[DeferredJob]:
    """The queued cross-checks; the benefit recomputations queued alongside are 6.7's."""
    assert isinstance(services.jobs, InMemoryJobQueue)
    return [job for job in services.jobs.jobs if job.task == CROSSCHECK_TASK]


def _crosscheck_job(user_id: UUID) -> DeferredJob:
    return DeferredJob(CROSSCHECK_TASK, {"user_id": str(user_id)}, f"{CROSSCHECK_TASK}:{user_id}")


async def _mismatches(services: CommandServices, user_id: UUID) -> list[Finding]:
    findings = await read_findings(services, user_id)
    return [f for f in findings if f.kind is FindingKind.INCOME_MISMATCH]


async def _seed_golden(services: CommandServices, user_id: UUID, document_id: str) -> UUID:
    golden: GoldenDocument = GOLDEN[document_id]
    assert golden.type is not None and golden.extraction is not None
    seeded = await seed_review(services, user_id, golden.type, golden.extraction, issues=())
    return seeded.document.id


async def _review_all(services: CommandServices, user_id: UUID, document_id: UUID) -> None:
    """Confirm everything still proposed from the document, as the user would."""
    facts = [
        f
        for f in await read_facts(services, user_id)
        if f.source_id == document_id and f.status is FactStatus.PROPOSED
    ]
    decisions = [
        d
        for d in await read_decisions(services, user_id)
        if d.document_id == document_id and d.status is DecisionStatus.PROPOSED
    ]
    input: dict[str, Any] = {
        "document_id": str(document_id),
        "facts": [{"fact_id": str(f.id), "action": "confirm"} for f in facts],
        "decisions": [{"decision_id": str(d.id), "action": "confirm"} for d in decisions],
    }
    await _user(services, user_id, "review_document", input)


async def _user(services: CommandServices, user_id: UUID, name: str, input: dict[str, Any]) -> None:
    await dispatch(
        services, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=new_id()
    )


async def _persona(
    services: CommandServices, documents: tuple[str, ...]
) -> tuple[UUID, list[UUID]]:
    user_id = await register(services)
    return user_id, [await _seed_golden(services, user_id, d) for d in documents]


def _confirmed(facts: list[Fact], key: str, month: date) -> Fact:
    (fact,) = [
        f
        for f in facts
        if f.key == key and f.status is FactStatus.CONFIRMED and f.valid_from == month
    ]
    return fact


# --- The golden story (task 3.3 notes) --------------------------------------------------------


async def test_aleksis_september_income_mismatches_after_review_only(
    services: CommandServices,
) -> None:
    user_id, documents = await _persona(services, ALEKSI)

    # Everything is still proposed: nothing a model read is cross-checked.
    await run_crosscheck(services, user_id)
    assert await _mismatches(services, user_id) == []

    for document_id in documents:
        await _review_all(services, user_id, document_id)
    assert _jobs(services) == [_crosscheck_job(user_id)] * len(documents)
    await run_crosscheck(services, user_id)

    (finding,) = await _mismatches(services, user_id)
    facts = await read_facts(services, user_id)
    earned = _confirmed(facts, EARNED, SEPTEMBER.start)
    other = _confirmed(facts, OTHER, SEPTEMBER.start)
    (september_row,) = [
        d
        for d in await read_decisions(services, user_id)
        if d.period is not None and d.period.start == SEPTEMBER.start
    ]
    decision = ObjectRef(type=ObjectType.DECISION, id=september_row.id)
    sources = (
        ObjectRef(type=ObjectType.FACT, id=earned.id),
        ObjectRef(type=ObjectType.FACT, id=other.id),
    )
    # 812,50 € wages + 597,60 € yleistuki against the 1 650,00 € the decision assumed; the
    # August row (905,00 €) equals the August payslip, and yleistuki has no income basis.
    assert finding.payload == IncomeMismatchPayload(
        period=SEPTEMBER,
        expected=Money(cents=165_000),
        expected_source=decision,
        observed=Money(cents=141_010),
        observed_sources=sources,
    )
    assert set(finding.related_objects) == {decision, *sources}
    assert (finding.status, finding.severity) == (FindingStatus.NEW, Severity.ATTENTION)
    assert (finding.title, finding.body) == (None, None)
    (event,) = [e for e in await read_events(services, user_id) if e.id == finding.origin_event_id]
    assert (event.command, event.actor_id) == ("record_crosscheck", CROSSCHECK_JOB)


async def test_sannas_consistent_income_adds_no_finding(services: CommandServices) -> None:
    user_id, documents = await _persona(services, SANNA)

    for document_id in documents:
        await _review_all(services, user_id, document_id)
    await run_crosscheck(services, user_id)

    assert await _mismatches(services, user_id) == []
    assert "record_crosscheck" in [e.command for e in await read_events(services, user_id)]


# --- Findings over time ---------------------------------------------------------------------


async def _seed_mismatch(services: CommandServices) -> tuple[UUID, Fact]:
    """An active decision assuming 1 650,00 € from September and 812,50 € confirmed wages."""
    user_id = await register(services)
    await seed_decision(
        services,
        user_id,
        period=DatePeriod(start=date(2026, 9, 1), end=date(2027, 4, 30)),
        income_basis_monthly=Money(cents=165_000),
    )
    wages = await seed_fact(
        services,
        user_id,
        FactStatus.CONFIRMED,
        key=EARNED,
        value=MoneyValue(value=Money(cents=81_250)),
        valid_from=SEPTEMBER.start,
        valid_to=SEPTEMBER.end,
    )
    return user_id, wages


async def _mismatch_case(services: CommandServices) -> tuple[UUID, Fact]:
    """`_seed_mismatch`, cross-checked once."""
    user_id, wages = await _seed_mismatch(services)
    await run_crosscheck(services, user_id)
    return user_id, wages


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents}}


async def test_a_rerun_adds_no_second_finding(services: CommandServices) -> None:
    user_id, _ = await _mismatch_case(services)

    await run_crosscheck(services, user_id)

    (finding,) = await _mismatches(services, user_id)
    assert finding.status is FindingStatus.NEW


async def test_a_correction_within_the_tolerance_withdraws_the_finding(
    services: CommandServices,
) -> None:
    user_id, wages = await _mismatch_case(services)

    await _user(
        services, user_id, "correct_fact", {"fact_id": str(wages.id), "value": _money(161_000)}
    )
    assert _jobs(services) == [_crosscheck_job(user_id)]
    await run_crosscheck(services, user_id)

    (finding,) = await _mismatches(services, user_id)
    assert finding.status is FindingStatus.DISMISSED
    (event,) = [
        e for e in await read_events(services, user_id) if e.command == "record_crosscheck"
    ][-1:]
    assert event.actor_id == CROSSCHECK_JOB


async def test_a_correction_still_off_replaces_the_finding(services: CommandServices) -> None:
    user_id, wages = await _mismatch_case(services)

    await _user(
        services, user_id, "correct_fact", {"fact_id": str(wages.id), "value": _money(90_000)}
    )
    await run_crosscheck(services, user_id)

    old, new = await _mismatches(services, user_id)
    assert old.status is FindingStatus.DISMISSED
    assert new.status is FindingStatus.NEW
    assert isinstance(new.payload, IncomeMismatchPayload)
    assert new.payload.observed == Money(cents=90_000)


@pytest.mark.parametrize(
    ("command", "status"),
    [("dismiss_finding", FindingStatus.DISMISSED), ("accept_finding", FindingStatus.ACCEPTED)],
)
async def test_a_mismatch_the_user_answered_is_not_raised_again(
    services: CommandServices, command: str, status: FindingStatus
) -> None:
    user_id, _ = await _mismatch_case(services)
    (finding,) = await _mismatches(services, user_id)

    await _user(services, user_id, command, {"finding_id": str(finding.id)})
    await run_crosscheck(services, user_id)

    (answered,) = await _mismatches(services, user_id)
    assert answered.status is status


async def test_a_superseded_decision_withdraws_its_finding(services: CommandServices) -> None:
    user_id, _ = await _mismatch_case(services)
    # A revising decision for the same benefit and months, reviewed by the user.
    revised = await _seed_golden(services, user_id, "aleksi-housing-allowance-revised")

    await _review_all(services, user_id, revised)
    await run_crosscheck(services, user_id)

    findings = await _mismatches(services, user_id)
    assert [f.status for f in findings] == [FindingStatus.DISMISSED, FindingStatus.NEW]
    decisions = {d.id: d for d in await read_decisions(services, user_id)}
    old, new = findings
    assert isinstance(old.payload, IncomeMismatchPayload)
    assert isinstance(new.payload, IncomeMismatchPayload)
    assert decisions[old.payload.expected_source.id].status is DecisionStatus.SUPERSEDED
    assert decisions[new.payload.expected_source.id].status is DecisionStatus.ACTIVE


async def test_a_deleted_user_is_skipped(services: CommandServices) -> None:
    user_id = await register(services)
    await _user(services, user_id, "delete_account", {"confirm": True})

    await run_crosscheck(services, user_id)


@pytest.mark.parametrize("actor", ["user", "agent"])
async def test_only_the_system_records_a_crosscheck(services: CommandServices, actor: str) -> None:
    user_id = await register(services)
    caller = Actor.user(user_id) if actor == "user" else Actor.agent("test_agent")

    with pytest.raises(ActorNotPermittedError):
        await dispatch(
            services,
            "record_crosscheck",
            {},
            actor=caller,
            user_id=user_id,
            idempotency_key=new_id(),
        )


# --- What asks for the job ------------------------------------------------------------------


@pytest.mark.parametrize("command", ["confirm_fact", "correct_fact"])
async def test_an_income_fact_command_queues_the_crosscheck(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    fact = await seed_fact(
        services,
        user_id,
        key=OTHER,
        value=MoneyValue(value=Money(cents=59_760)),
        valid_from=SEPTEMBER.start,
        valid_to=SEPTEMBER.end,
    )
    input: dict[str, Any] = {"fact_id": str(fact.id)}
    if command == "correct_fact":
        input["value"] = _money(60_000)

    await _user(services, user_id, command, input)

    assert _jobs(services) == [_crosscheck_job(user_id)]


async def test_accepting_an_agents_income_proposal_queues_the_crosscheck(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    fact = await seed_fact(
        services,
        user_id,
        key=EARNED,
        value=MoneyValue(value=Money(cents=81_250)),
        valid_from=SEPTEMBER.start,
        valid_to=SEPTEMBER.end,
    )
    proposal = await seed_proposal(services, user_id, fact.id)

    # accept_finding runs confirm_fact nested in its transaction; the effects run after it commits.
    await _user(services, user_id, "accept_finding", {"finding_id": str(proposal.id)})

    assert _jobs(services) == [_crosscheck_job(user_id)]


@pytest.mark.parametrize("command", ["confirm_fact", "correct_fact", "dismiss_fact"])
async def test_other_fact_commands_queue_nothing(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    rent = await seed_fact(services, user_id)
    input: dict[str, Any] = {"fact_id": str(rent.id)}
    if command == "correct_fact":
        input["value"] = _money(80_000)

    await _user(services, user_id, command, input)

    assert _jobs(services) == []


async def test_a_review_without_income_or_decisions_queues_nothing(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    document_id = await _seed_golden(services, user_id, "aleksi-rental-agreement")

    await _review_all(services, user_id, document_id)

    assert _jobs(services) == []


async def test_a_review_of_a_decision_queues_the_crosscheck(services: CommandServices) -> None:
    user_id = await register(services)
    document_id = await _seed_golden(services, user_id, "aleksi-yleistuki")

    await _review_all(services, user_id, document_id)

    assert _jobs(services) == [_crosscheck_job(user_id)]


async def test_the_worker_runs_the_queued_crosscheck(services: CommandServices) -> None:
    user_id, _ = await _seed_mismatch(services)
    job = _crosscheck_job(user_id)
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
    (finding,) = await _mismatches(services, user_id)
    assert finding.status is FindingStatus.NEW
