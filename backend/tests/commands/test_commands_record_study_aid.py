"""record_study_aid: the student's study grant and housing supplement per month of one year
become confirmed facts, a month's earlier one superseded (user only; ADR-0034, 2; phase 12 D9)."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from command_support import NOW, read_events, read_facts, register

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import Money, MoneyValue

AID = "benefits.study_aid_monthly"


def _month(month: str, cents: Any) -> dict[str, Any]:
    return {"month": f"{month}-01", "amount": {"cents": cents}}


async def _record(
    services: CommandServices,
    user_id: UUID,
    months: list[dict[str, Any]],
    year: int = 2026,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        "record_study_aid",
        {"year": year, "months": months},
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _fact_ref(fact: Fact) -> ResultRef:
    return ResultRef(type=ObjectType.FACT, id=fact.id, status=fact.status.value)


async def test_each_month_becomes_a_confirmed_user_fact_valid_that_month(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    result = await _record(
        services, user_id, [_month("2026-01", 57_538), _month("2026-02", 57_538)]
    )

    january, february = await read_facts(services, user_id)
    assert january == Fact(
        id=january.id,
        user_id=user_id,
        key=AID,
        value=MoneyValue(value=Money(cents=57_538)),
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 1, 31),
        status=FactStatus.CONFIRMED,
        source_type=ProvenanceKind.USER,
        created_at=NOW,
        updated_at=NOW,
        origin_event_id=result.event_id,
    )
    assert (february.valid_from, february.valid_to) == (date(2026, 2, 1), date(2026, 2, 28))
    assert result.objects == (_fact_ref(january), _fact_ref(february))


async def test_a_month_supersedes_its_earlier_fact_and_leaves_the_others(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _record(services, user_id, [_month("2026-01", 50_000), _month("2026-02", 50_000)])

    result = await _record(services, user_id, [_month("2026-02", 60_000)])

    january, february, replaced = await read_facts(services, user_id)
    assert january.status is FactStatus.CONFIRMED
    assert (february.status, february.valid_to) == (FactStatus.SUPERSEDED, date(2026, 2, 28))
    assert replaced.status is FactStatus.CONFIRMED
    assert replaced.value == MoneyValue(value=Money(cents=60_000))
    assert (replaced.valid_from, replaced.valid_to) == (date(2026, 2, 1), date(2026, 2, 28))
    assert replaced.supersedes_id == february.id
    assert result.objects == (_fact_ref(february), _fact_ref(replaced))


async def test_an_unchanged_month_writes_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    await _record(services, user_id, [_month("2026-01", 50_000)])
    before = await read_facts(services, user_id)

    result = await _record(services, user_id, [_month("2026-01", 50_000)])

    assert await read_facts(services, user_id) == before
    assert result.objects == ()


async def test_zero_removes_a_month(services: CommandServices) -> None:
    user_id = await register(services)
    await _record(services, user_id, [_month("2026-01", 50_000), _month("2026-02", 50_000)])

    result = await _record(services, user_id, [_month("2026-02", 0), _month("2026-03", 0)])

    january, february = await read_facts(services, user_id)
    assert january.status is FactStatus.CONFIRMED
    assert february.status is FactStatus.SUPERSEDED
    # No fact is written for a month without aid, nor for March, which had none.
    assert result.objects == (_fact_ref(february),)


async def test_a_past_year_can_be_recorded(services: CommandServices) -> None:
    user_id = await register(services)

    await _record(services, user_id, [_month("2025-09", 50_000)], year=2025)

    (fact,) = await read_facts(services, user_id)
    assert fact.valid_from == date(2025, 9, 1)


async def test_writes_one_event_and_asks_for_the_benefits_to_be_recomputed(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)

    result = await _record(services, user_id, [_month("2026-01", 50_000)])

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", "record_study_aid"]
    assert events[-1].id == result.event_id
    assert recomputations == [user_id]


@pytest.mark.parametrize(
    "input",
    [
        {},
        {"year": 2026},
        {"year": 2026, "months": []},
        # A month outside the year.
        {"year": 2026, "months": [_month("2025-12", 100)]},
        {"year": 2026, "months": [_month("2027-01", 100)]},
        # A negative amount; cents are whole.
        {"year": 2026, "months": [_month("2026-01", -1)]},
        {"year": 2026, "months": [_month("2026-01", 100.5)]},
        {"year": 2026, "months": [{"month": "2026-01-01", "amount": 100}]},
        # A month is the first day of a month, and appears once.
        {"year": 2026, "months": [{"month": "2026-01-15", "amount": {"cents": 100}}]},
        {"year": 2026, "months": [_month("2026-01", 100), _month("2026-01", 200)]},
        # More than twelve months.
        {"year": 2026, "months": [_month(f"2026-{m:02d}", 100) for m in range(1, 13)] * 2},
        {"year": 2026, "months": [_month("2026-01", 100)] * 13},
        # A year the calendar doesn't know.
        {"year": 1900, "months": [_month("1900-01", 100)]},
        {"year": 2100, "months": [_month("2100-01", 100)]},
        {"year": 2026, "months": [_month("2026-01", 100)], "note": "x"},
    ],
)
async def test_invalid_input(services: CommandServices, input: dict[str, Any]) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await dispatch(
            services,
            "record_study_aid",
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert await read_facts(services, user_id) == []


async def test_twelve_months_are_accepted(services: CommandServices) -> None:
    user_id = await register(services)

    await _record(services, user_id, [_month(f"2026-{m:02d}", 100) for m in range(1, 13)])

    assert len(await read_facts(services, user_id)) == 12


@pytest.mark.parametrize("actor", [Actor.agent("onboarding"), Actor.system("test_job")])
async def test_only_the_user_may_record(services: CommandServices, actor: Actor) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _record(services, user_id, [_month("2026-01", 100)], actor=actor)
    assert await read_facts(services, user_id) == []


async def test_unknown_user(services: CommandServices) -> None:
    with pytest.raises(ObjectNotFoundError):
        await _record(services, new_id(), [_month("2026-01", 100)])


async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    key = new_id()
    first = await _record(services, user_id, [_month("2026-01", 100)], key=key)

    again = await _record(services, user_id, [_month("2026-01", 100)], key=key)

    assert again == first.evolve(replayed=True)
    assert len(await read_facts(services, user_id)) == 1
    assert len(await read_events(services, user_id)) == 2
