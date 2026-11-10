"""The seed's benefits (task 6.7, D18): `just seed` recomputes them once, last, on the persona's
`seeded_on`; the seeds of the agents' tests and the agent eval leave them alone, so the case file
every recorded agent request read stays the same.

On the test database, with D12's reviewed parameters (`seed_rule_parameters`). Values are TEST
values; the persona amounts are those task 6.6 computed from the golden objects in memory.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Final
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from corpus_support import seed_rule_parameters
from raindeer.commands import registry
from raindeer.commands._benefits import RECOMPUTE_JOB, RECOMPUTE_TASK
from raindeer.commands._framework import CommandServices, FrozenClock, InMemoryJobQueue
from raindeer.db.repositories import (
    BenefitRepository,
    EventRepository,
    FindingRepository,
    UserKeyRepository,
)
from raindeer.domain.findings import (
    CalculationDiffersPayload,
    FindingKind,
    PossibleEntitlementPayload,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.models import Benefit, Finding
from raindeer.domain.statuses import BenefitStatus, FindingStatus
from raindeer.domain.values import Money
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.assess import StoredAssessment
from raindeer.evals.seed import SEED_TIME, load_persona, seed_persona
from raindeer.security.crypto import FieldCipher
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.memory import InMemoryDocumentStore

HA, YT, TT = BenefitCode.HOUSING_ALLOWANCE, BenefitCode.YLEISTUKI, BenefitCode.TOIMEENTULOTUKI
KEYS: Final = EnvKeyProvider(b"\x5e" * 32)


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
    yield CommandServices(
        session_factory=factory,
        key_provider=KEYS,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FrozenClock(datetime(2026, 1, 1, 9, tzinfo=UTC)),
        registry=registry,
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def _cipher(session: AsyncSession, user_id: UUID) -> FieldCipher:
    wrapped = await UserKeyRepository(session).get(user_id)
    assert wrapped is not None
    return FieldCipher(KEYS.unwrap(wrapped.wrapped, wrapped.key_version, user_id), user_id)


async def _benefits(services: CommandServices, user_id: UUID) -> dict[BenefitCode, Benefit]:
    async with services.session_factory() as session:
        rows = await BenefitRepository(session, await _cipher(session, user_id)).list()
    assert len({b.benefit_code for b in rows}) == len(rows), "one row per benefit"
    return {b.benefit_code: b for b in rows}


async def _findings(services: CommandServices, user_id: UUID, kind: FindingKind) -> list[Finding]:
    async with services.session_factory() as session:
        found = await FindingRepository(session, await _cipher(session, user_id)).list()
    return [f for f in found if f.kind is kind]


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    async with services.session_factory() as session:
        return [e.command for e in await EventRepository(session, user_id).list()]


def _eur(amount: str) -> Money:
    euros, cents = amount.split(".")
    return Money(cents=int(euros) * 100 + int(cents))


async def test_just_seed_recomputes_aleksis_benefits_last_on_his_seeding_day(
    services: CommandServices,
) -> None:
    persona = load_persona("aleksi")

    user_id = await seed_persona(services, persona, f"TEST-{new_id()}", benefits=True)

    commands = await _commands(services, user_id)
    assert commands[-1] == "recompute_benefits"
    assert commands.count("recompute_benefits") == 1
    benefits = await _benefits(services, user_id)
    assert {code: (b.status, b.amount_monthly) for code, b in benefits.items()} == {
        HA: (BenefitStatus.PAID, _eur("412.00")),
        # 37,21 EUR a day x 21,5 (D14).
        YT: (BenefitStatus.PAID, _eur("800.02")),
        TT: (BenefitStatus.NOT_RELEVANT, None),
    }
    seeded_at = datetime.combine(persona.seeded_on, SEED_TIME, UTC)
    for benefit in benefits.values():
        assert (benefit.rules_version, benefit.created_at) == (RULES_VERSION, seeded_at)
        stored = StoredAssessment.model_validate(benefit.trace)
        assert stored.assessment.trace.month == persona.seeded_on.replace(day=1)

    # One per differing housing allowance decision row; the yleistuki decision reproduces.
    differs = await _findings(services, user_id, FindingKind.CALCULATION_DIFFERS)
    payloads = sorted(
        (f.payload for f in differs if isinstance(f.payload, CalculationDiffersPayload)),
        key=lambda p: p.month,
    )
    assert [
        (p.benefit_code, p.month, p.decision_amount, p.calculated_amount) for p in payloads
    ] == [
        (HA, date(2026, 8, 1), _eur("455.00"), _eur("262.50")),
        (HA, date(2026, 9, 1), _eur("412.00"), Money.zero()),
    ]
    assert {f.status for f in differs} == {FindingStatus.NEW}
    assert await _findings(services, user_id, FindingKind.POSSIBLE_ENTITLEMENT) == []


async def test_the_agents_seed_leaves_benefits_alone(services: CommandServices) -> None:
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")

    assert "recompute_benefits" not in await _commands(services, user_id)
    assert await _benefits(services, user_id) == {}
    assert await _findings(services, user_id, FindingKind.CALCULATION_DIFFERS) == []
    # The jobs the seed's commands asked for went to its own queue, never to the caller's.
    assert isinstance(services.jobs, InMemoryJobQueue)
    assert [j for j in services.jobs.jobs if j.task == RECOMPUTE_TASK] == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("sanna", {YT: (BenefitStatus.MAYBE_ELIGIBLE, "179.96")}),
        ("jari", {HA: (BenefitStatus.MAYBE_ELIGIBLE, "290.85")}),
        (
            "iida",
            {
                HA: (BenefitStatus.MAYBE_ELIGIBLE, "350.00"),
                TT: (BenefitStatus.MAYBE_ELIGIBLE, "164.56"),
            },
        ),
    ],
)
async def test_the_seeded_estimates_match_the_in_memory_assessment(
    services: CommandServices,
    name: str,
    expected: dict[BenefitCode, tuple[BenefitStatus, str]],
) -> None:
    user_id = await seed_persona(services, load_persona(name), f"TEST-{new_id()}", benefits=True)

    benefits = await _benefits(services, user_id)
    assert set(benefits) == {YT, HA, TT}
    for code, (status, amount) in expected.items():
        assert (benefits[code].status, benefits[code].amount_monthly) == (status, _eur(amount))
    raised = {
        f.payload.benefit_code: f
        for f in await _findings(services, user_id, FindingKind.POSSIBLE_ENTITLEMENT)
        if isinstance(f.payload, PossibleEntitlementPayload)
    }
    maybe = {c for c, b in benefits.items() if b.status is BenefitStatus.MAYBE_ELIGIBLE}
    assert set(raised) == maybe
    async with services.session_factory() as session:
        events = await EventRepository(session, user_id).list()
    assert events[-1].actor_id == RECOMPUTE_JOB
