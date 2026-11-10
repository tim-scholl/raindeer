"""GET /v1/benefits: benefits by status group, with provenance and the latest decision."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import BenefitStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money


async def _benefits(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[Seeder, Callable[[], Any]]:
    user_id = await register(services)
    sign_in(user_id)

    async def get() -> Any:
        response = await client.get("/v1/benefits")
        assert response.status_code == 200
        return response.json()["benefits"]

    return Seeder(services, user_id), get


async def test_a_benefit_with_its_basis_and_latest_decision(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _benefits(services, sign_in, client)
    document = await seed.document()
    older = await seed.decision(document.id, decision_date=date(2026, 5, 3))
    latest = await seed.decision(document.id, decision_date=date(2026, 9, 16))
    # Neither a superseded decision nor one about another benefit counts.
    await seed.decision(
        document.id, decision_date=date(2026, 9, 20), status=DecisionStatus.SUPERSEDED
    )
    await seed.decision(document.id, decision_date=date(2026, 9, 25), benefit=BenefitCode.YLEISTUKI)
    basis = (ObjectRef(type=ObjectType.DECISION, id=older.id),)
    benefit = await seed.benefit(
        benefit_code=BenefitCode.HOUSING_ALLOWANCE,
        status=BenefitStatus.CHANGED,
        amount_monthly=Money(cents=41_200),
        period=DatePeriod(start=date(2026, 10, 1), end=date(2027, 3, 31)),
        basis=basis,
    )

    (item,) = await get()

    assert item == {
        "id": str(benefit.id),
        "benefit_code": "housing_allowance",
        "status": "changed",
        "amount_monthly": {
            "value": {"cents": 41_200, "currency": "EUR"},
            "provenance": "calculated",
        },
        "period": {
            "value": {"start": "2026-10-01", "end": "2027-03-31"},
            "provenance": "calculated",
        },
        "basis": [{"type": "decision", "id": str(older.id)}],
        "rules_version": "rules-v0",
        "latest_decision": {
            "id": str(latest.id),
            "document_id": str(document.id),
            "authority": "kela",
            "benefit": "housing_allowance",
            "decision_date": {"value": "2026-09-16", "provenance": "document"},
            "status": "active",
        },
        # A row seeded without a calculation (the traces: test_queries_benefits_http.py).
        "trace": None,
        "missing": [],
        "reproduction": None,
        "updated_at": NOW.isoformat().replace("+00:00", "Z"),
    }


@pytest.mark.parametrize("status", [DecisionStatus.PROPOSED, DecisionStatus.DISMISSED])
async def test_an_unreviewed_or_dismissed_decision_is_not_the_latest(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: DecisionStatus,
) -> None:
    seed, get = await _benefits(services, sign_in, client)
    document = await seed.document()
    active = await seed.decision(document.id, decision_date=date(2026, 5, 3))
    await seed.decision(document.id, decision_date=date(2026, 9, 16), status=status)
    await seed.decision(
        document.id,
        decision_date=date(2026, 9, 16),
        benefit=BenefitCode.YLEISTUKI,
        status=status,
    )
    await seed.benefit(benefit_code=BenefitCode.HOUSING_ALLOWANCE)
    await seed.benefit(benefit_code=BenefitCode.YLEISTUKI)

    items = {item["benefit_code"]: item for item in await get()}

    assert items["housing_allowance"]["latest_decision"]["id"] == str(active.id)
    assert items["yleistuki"]["latest_decision"] is None


async def test_a_possible_entitlement_is_estimated(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _benefits(services, sign_in, client)
    await seed.benefit(
        benefit_code=BenefitCode.TOIMEENTULOTUKI, status=BenefitStatus.MAYBE_ELIGIBLE
    )

    (item,) = await get()

    assert item["amount_monthly"]["provenance"] == "estimated"
    assert item["period"]["provenance"] == "estimated"
    assert item["latest_decision"] is None


async def test_no_amount_or_period(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _benefits(services, sign_in, client)
    await seed.benefit(status=BenefitStatus.NOT_RELEVANT, amount_monthly=None, period=None)

    (item,) = await get()

    assert (item["amount_monthly"], item["period"]) == (None, None)


async def test_grouped_by_status_then_benefit(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _benefits(services, sign_in, client)
    seeded = [
        (BenefitStatus.NOT_RELEVANT, BenefitCode.OTHER),
        (BenefitStatus.ENDED, BenefitCode.OTHER),
        (BenefitStatus.MAYBE_ELIGIBLE, BenefitCode.TOIMEENTULOTUKI),
        (BenefitStatus.PAID, BenefitCode.HOUSING_ALLOWANCE),
        (BenefitStatus.CHANGED, BenefitCode.YLEISTUKI),
        (BenefitStatus.PAID, BenefitCode.YLEISTUKI),
    ]
    for status, code in seeded:
        await seed.benefit(status=status, benefit_code=code)

    items = await get()

    assert [(b["status"], b["benefit_code"]) for b in items] == [
        ("paid", "yleistuki"),
        ("paid", "housing_allowance"),
        ("changed", "yleistuki"),
        ("maybe_eligible", "toimeentulotuki"),
        ("ended", "other"),
        ("not_relevant", "other"),
    ]
