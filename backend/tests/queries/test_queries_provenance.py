"""GET /v1/provenance/{type}/{id}: the event that created an object, the events that changed
it, and for a fact the chain of facts it replaced. Facts are made by the real commands."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, FixedClock, Seeder, register

from raindeer.commands._framework import Actor, CommandResult, CommandServices, dispatch
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import FactStatus

RENT = "housing.rent_monthly"


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents}}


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


def _created(result: CommandResult, type: ObjectType, status: str) -> UUID:
    (ref,) = [ref for ref in result.objects if ref.type is type and ref.status == status]
    return ref.id


async def _answer(
    services: CommandServices, user_id: UUID, cents: int, actor: Actor | None = None
) -> CommandResult:
    input = {"answers": [{"key": RENT, "value": _money(cents)}]}
    return await _run(services, user_id, "answer_onboarding", input, actor)


def _event(result: CommandResult, command: str, actor_kind: str, name: str | None) -> Any:
    return {
        "event_id": str(result.event_id),
        "command": command,
        "actor_kind": actor_kind,
        "actor_name": name,
        "created_at": NOW.isoformat().replace("+00:00", "Z"),
    }


@pytest.fixture
async def user_id(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    user_id = await register(services)
    sign_in(user_id)
    return user_id


async def _provenance(client: httpx.AsyncClient, type: str, id: UUID) -> Any:
    response = await client.get(f"/v1/provenance/{type}/{id}")
    assert response.status_code == 200, response.text
    return response.json()


async def test_an_onboarding_answer(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    answered = await _answer(services, user_id, 78_000)
    fact_id = _created(answered, ObjectType.FACT, "confirmed")

    body = await _provenance(client, "fact", fact_id)

    origin = _event(answered, "answer_onboarding", "user", None)
    assert body == {
        "chain": [
            {
                "type": "fact",
                "id": str(fact_id),
                "status": "confirmed",
                "source": "onboarding_answer",
                "origin": origin,
                "history": [origin],
            }
        ]
    }


async def test_a_corrected_fact(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    answered = await _answer(services, user_id, 78_000)
    old_id = _created(answered, ObjectType.FACT, "confirmed")
    corrected = await _run(
        services, user_id, "correct_fact", {"fact_id": str(old_id), "value": _money(80_000)}
    )
    new_id_ = _created(corrected, ObjectType.FACT, "confirmed")

    body = await _provenance(client, "fact", new_id_)

    correction = _event(corrected, "correct_fact", "user", None)
    answer = _event(answered, "answer_onboarding", "user", None)
    assert body["chain"] == [
        {
            "type": "fact",
            "id": str(new_id_),
            "status": "confirmed",
            "source": "correction",
            "origin": correction,
            "history": [correction],
        },
        {
            "type": "fact",
            "id": str(old_id),
            "status": "superseded",
            "source": "onboarding_answer",
            "origin": answer,
            "history": [answer, correction],
        },
    ]


async def test_a_confirmed_agent_proposed_fact(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    proposed = await _answer(services, user_id, 78_000, Actor.agent("test_agent"))
    fact_id = _created(proposed, ObjectType.FACT, "proposed")
    confirmed = await _run(services, user_id, "confirm_fact", {"fact_id": str(fact_id)})

    body = await _provenance(client, "fact", fact_id)

    agent_answer = _event(proposed, "answer_onboarding", "agent", "test_agent")
    assert body["chain"] == [
        {
            "type": "fact",
            "id": str(fact_id),
            "status": "confirmed",
            # The user confirmed it, but the value is the agent's, not the user's answer.
            "source": "agent_proposal",
            "origin": agent_answer,
            "history": [agent_answer, _event(confirmed, "confirm_fact", "user", None)],
        }
    ]


async def test_a_proposal_accepted_from_the_inbox(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    proposed = await _answer(services, user_id, 78_000, Actor.agent("test_agent"))
    fact_id = _created(proposed, ObjectType.FACT, "proposed")
    finding_id = _created(proposed, ObjectType.FINDING, "new")
    accepted = await _run(services, user_id, "accept_finding", {"finding_id": str(finding_id)})

    (step,) = (await _provenance(client, "fact", fact_id))["chain"]

    # The follow-up confirm_fact has its own event in the same correlation.
    commands = [(event["command"], event["actor_kind"]) for event in step["history"]]
    assert commands == [
        ("answer_onboarding", "agent"),
        ("accept_finding", "user"),
        ("confirm_fact", "user"),
    ]
    assert step["history"][1]["event_id"] == str(accepted.event_id)
    assert (step["status"], step["source"]) == ("confirmed", "agent_proposal")


async def test_a_repeated_answer_chains_to_the_earlier_one(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient, clock: FixedClock
) -> None:
    first = await _answer(services, user_id, 78_000)
    clock.value = NOW + timedelta(days=1)
    second = await _answer(services, user_id, 80_000)
    new_fact = _created(second, ObjectType.FACT, "confirmed")

    chain = (await _provenance(client, "fact", new_fact))["chain"]

    assert [(step["status"], step["source"]) for step in chain] == [
        ("confirmed", "onboarding_answer"),
        ("superseded", "onboarding_answer"),
    ]
    assert chain[1]["id"] == str(_created(first, ObjectType.FACT, "confirmed"))
    assert chain[0]["origin"]["created_at"] == "2026-09-30T10:00:00Z"


async def test_a_fact_from_an_unknown_source(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    # Seeded directly: its origin is the registration, which doesn't explain the value.
    fact = await Seeder(services, user_id).fact(FactStatus.CONFIRMED)

    (step,) = (await _provenance(client, "fact", fact.id))["chain"]

    assert step["source"] == "unknown"
    assert step["origin"]["command"] == "register_user"
    assert (step["origin"]["actor_kind"], step["origin"]["actor_name"]) == (
        "system",
        "test_setup",
    )
    assert step["history"] == []


async def test_an_object_other_than_a_fact(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    created = await _run(services, user_id, "create_draft", {"type": "data_request"})
    draft_id = _created(created, ObjectType.DRAFT, "drafting")

    body = await _provenance(client, "draft", draft_id)

    origin = _event(created, "create_draft", "user", None)
    assert body == {
        "chain": [
            {
                "type": "draft",
                "id": str(draft_id),
                "status": "drafting",
                "source": None,
                "origin": origin,
                "history": [origin],
            }
        ]
    }


async def test_another_users_object_is_not_found(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    other = await register(services)
    answered = await _answer(services, other, 78_000)
    fact_id = _created(answered, ObjectType.FACT, "confirmed")

    response = await client.get(f"/v1/provenance/fact/{fact_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


@pytest.mark.parametrize("type", ["fact", "draft", "user", "event"])
async def test_unknown_or_unsupported_object_is_not_found(
    user_id: UUID, client: httpx.AsyncClient, type: str
) -> None:
    # Users and events have no provenance of their own; an id of the right type that isn't
    # there looks the same.
    id = user_id if type == "user" else new_id()
    response = await client.get(f"/v1/provenance/{type}/{id}")
    assert response.status_code == 404


async def test_type_must_be_an_object_type(user_id: UUID, client: httpx.AsyncClient) -> None:
    response = await client.get(f"/v1/provenance/widget/{new_id()}")
    assert response.status_code == 422


async def test_a_corrected_agent_proposal(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    proposed = await _answer(services, user_id, 78_000, Actor.agent("test_agent"))
    proposed_id = _created(proposed, ObjectType.FACT, "proposed")
    corrected = await _run(
        services, user_id, "correct_fact", {"fact_id": str(proposed_id), "value": _money(80_000)}
    )

    chain = (await _provenance(client, "fact", _created(corrected, ObjectType.FACT, "confirmed")))[
        "chain"
    ]

    assert [(step["status"], step["source"]) for step in chain] == [
        ("confirmed", "correction"),
        ("superseded", "agent_proposal"),
    ]
