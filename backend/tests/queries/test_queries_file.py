"""GET /v1/file: open facts with provenance, in registry order."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import BooleanValue, CodeValue, IntegerValue, Money, MoneyValue


async def _file(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[Seeder, Callable[[], Any]]:
    user_id = await register(services)
    sign_in(user_id)

    async def get() -> Any:
        response = await client.get("/v1/file")
        assert response.status_code == 200
        return response.json()["facts"]

    return Seeder(services, user_id), get


async def test_a_fact_from_a_document(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _file(services, sign_in, client)
    document = await seed.document()
    earlier = await seed.fact(FactStatus.SUPERSEDED)
    fact = await seed.fact(
        FactStatus.PROPOSED,
        value=MoneyValue(value=Money(cents=81_000)),
        source_type=ProvenanceKind.DOCUMENT,
        source_id=document.id,
        valid_from=date(2026, 10, 1),
        supersedes_id=earlier.id,
    )

    (item,) = await get()

    assert item == {
        "id": str(fact.id),
        "key": "housing.rent_monthly",
        "category": "housing",
        "value": {"type": "money", "value": {"cents": 81_000, "currency": "EUR"}},
        "unit": "eur_per_month",
        "periodic": False,
        "provenance": "document",
        "source_id": str(document.id),
        "valid_from": "2026-10-01",
        "valid_to": None,
        "status": "proposed",
        "supersedes_id": str(earlier.id),
        "created_at": NOW.isoformat().replace("+00:00", "Z"),
        "updated_at": NOW.isoformat().replace("+00:00", "Z"),
        "actions": ["confirm_fact", "correct_fact", "dismiss_fact"],
    }


@pytest.mark.parametrize(
    ("status", "actions"),
    [
        (FactStatus.PROPOSED, ["confirm_fact", "correct_fact", "dismiss_fact"]),
        (FactStatus.CONFIRMED, ["correct_fact"]),
        (FactStatus.SUPERSEDED, None),
        (FactStatus.DISMISSED, None),
    ],
)
async def test_only_open_facts_with_their_actions(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: FactStatus,
    actions: list[str] | None,
) -> None:
    seed, get = await _file(services, sign_in, client)
    await seed.fact(status)

    facts = await get()

    assert [f["actions"] for f in facts] == ([] if actions is None else [actions])


async def test_facts_follow_the_registry_order_then_age(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _file(services, sign_in, client)
    benefit = await seed.fact(key="benefits.receives_yleistuki", value=BooleanValue(value=True))
    rent_confirmed = await seed.fact()
    adults = await seed.fact(key="household.adults", value=IntegerValue(value=1))
    rent_proposed = await seed.fact(FactStatus.PROPOSED)
    housing_type = await seed.fact(key="housing.type", value=CodeValue(value="rental"))

    facts = await get()

    assert [(f["key"], f["id"]) for f in facts] == [
        ("household.adults", str(adults.id)),
        ("housing.type", str(housing_type.id)),
        ("housing.rent_monthly", str(rent_confirmed.id)),
        ("housing.rent_monthly", str(rent_proposed.id)),
        ("benefits.receives_yleistuki", str(benefit.id)),
    ]
    assert [f["unit"] for f in facts] == ["persons", None, "eur_per_month", "eur_per_month", None]
    assert [f["category"] for f in facts] == [
        "household",
        "housing",
        "housing",
        "housing",
        "benefits",
    ]


async def test_a_monthly_key_is_marked_periodic(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    # The file shows a key recorded month by month as one row with its months (task 10.6).
    seed, get = await _file(services, sign_in, client)
    await seed.fact()
    await seed.fact(
        key="income.earned_monthly_gross",
        value=MoneyValue(value=Money(cents=118_000)),
        valid_from=date(2026, 9, 1),
        valid_to=date(2026, 9, 30),
    )

    facts = await get()

    assert [(f["key"], f["periodic"]) for f in facts] == [
        ("housing.rent_monthly", False),
        ("income.earned_monthly_gross", True),
    ]
