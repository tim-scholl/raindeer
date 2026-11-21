"""GET /v1/me: the signed-in user's preferences and onboarding state (task 8.1)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from query_support import FixedClock, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import CodeValue
from raindeer.queries.catalog import ShowIfAnswered, load_catalog
from raindeer.queries.me import _shown

ALL_REQUIRED = [
    "household_adults",
    "household_children",
    "housing_type",
    "housing_municipality",
    "situation_main",
    "benefits_yleistuki",
    "benefits_housing_allowance",
    "benefits_toimeentulotuki",
]


async def _command(client: httpx.AsyncClient, name: str, body: dict[str, Any]) -> None:
    response = await client.post(
        f"/v1/commands/{name}", json=body, headers={"Idempotency-Key": str(new_id())}
    )
    assert response.status_code == 200, response.text


async def _me(client: httpx.AsyncClient) -> Any:
    response = await client.get("/v1/me")
    assert response.status_code == 200
    return response.json()


async def test_a_new_user_has_the_defaults_and_every_required_question_missing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    assert await _me(client) == {
        "locale": "fi",
        "plain_language": False,
        "email_reminders": True,
        "onboarding": {"catalog_version": 1, "missing_required": ALL_REQUIRED},
        "today": "2026-09-29",
    }


async def test_preferences_after_update_preferences(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    await _command(
        client,
        "update_preferences",
        {"locale": "sv", "plain_language": True, "email_reminders": False},
    )

    body = await _me(client)
    assert (body["locale"], body["plain_language"], body["email_reminders"]) == ("sv", True, False)


async def test_answered_questions_leave_the_missing_list(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    await _command(
        client,
        "answer_onboarding",
        {
            "answers": [
                {"key": "household.adults", "value": {"type": "integer", "value": 1}},
                {"key": "housing.type", "value": {"type": "code", "value": "rental"}},
            ]
        },
    )

    # Rental shows the rent question, which is required.
    missing = (await _me(client))["onboarding"]["missing_required"]
    assert missing == [
        "household_children",
        "housing_rent",
        "housing_municipality",
        "situation_main",
        "benefits_yleistuki",
        "benefits_housing_allowance",
        "benefits_toimeentulotuki",
    ]

    await _command(
        client,
        "answer_onboarding",
        {
            "answers": [
                {"key": "household.children", "value": {"type": "integer", "value": 0}},
                {
                    "key": "housing.rent_monthly",
                    "value": {"type": "money", "value": {"cents": 81_000}},
                },
                {"key": "housing.municipality", "value": {"type": "code", "value": "helsinki"}},
                {"key": "situation.main", "value": {"type": "code", "value": "student"}},
                {
                    "key": "benefits.receives_yleistuki",
                    "value": {"type": "boolean", "value": False},
                },
                {
                    "key": "benefits.receives_housing_allowance",
                    "value": {"type": "boolean", "value": False},
                },
                {
                    "key": "benefits.receives_toimeentulotuki",
                    "value": {"type": "boolean", "value": False},
                },
            ]
        },
    )

    assert (await _me(client))["onboarding"]["missing_required"] == []


async def test_a_hidden_required_question_is_not_missing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    await _command(
        client,
        "answer_onboarding",
        {
            "answers": [
                {"key": "housing.type", "value": {"type": "code", "value": "owner_occupied"}}
            ]
        },
    )

    missing = (await _me(client))["onboarding"]["missing_required"]
    assert "housing_type" not in missing
    assert "housing_rent" not in missing


async def test_a_proposed_fact_does_not_answer_a_question(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    await Seeder(services, user_id).fact(
        FactStatus.PROPOSED, key="housing.type", value=CodeValue(value="rental")
    )

    missing = (await _me(client))["onboarding"]["missing_required"]
    # Neither answered nor shown: the rent question hangs on a confirmed housing type.
    assert "housing_type" in missing
    assert "housing_rent" not in missing


def test_an_answered_rule_shows_its_question_once_its_key_is_answered() -> None:
    (question,) = [
        q
        for section in load_catalog().onboarding.sections
        for q in section.questions
        if isinstance(q.show_if, ShowIfAnswered)
    ]
    kind = question.show_if.fact_key  # type: ignore[union-attr]
    assert not _shown(question, {})
    assert _shown(question, {kind: CodeValue(value="other")})


async def test_today_is_the_helsinki_date_of_the_clock(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    clock: FixedClock,
) -> None:
    sign_in(await register(services))

    # 22:30 UTC on the 31st is already the 1st in Helsinki (UTC+2 in winter).
    clock.value = datetime(2026, 10, 31, 22, 30, tzinfo=UTC)
    assert (await _me(client))["today"] == "2026-11-01"
    clock.value = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)
    assert (await _me(client))["today"] == "2026-10-05"
