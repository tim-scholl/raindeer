"""answer_onboarding: a user's answers become confirmed facts, an agent's become proposals."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_fact,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus
from raindeer.domain.values import CodeValue, Money, MoneyValue

RENT = "housing.rent_monthly"
# The fixed clock's date in Helsinki.
TODAY = date(2026, 9, 29)
LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("onboarding")


def money(cents: Any) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents}}


def code(value: str) -> dict[str, Any]:
    return {"type": "code", "value": value}


def integer(value: int) -> dict[str, Any]:
    return {"type": "integer", "value": value}


def _fact_ref(fact: Fact) -> ResultRef:
    return ResultRef(type=ObjectType.FACT, id=fact.id, status=fact.status.value)


async def _dispatch(
    services: CommandServices,
    user_id: UUID,
    input: dict[str, Any],
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        "answer_onboarding",
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


async def _answer(
    services: CommandServices, user_id: UUID, answers: dict[str, Any], actor: Actor | None = None
) -> CommandResult:
    input = {"answers": [{"key": key, "value": value} for key, value in answers.items()]}
    return await _dispatch(services, user_id, input, actor)


async def test_user_answers_become_confirmed_facts(services: CommandServices) -> None:
    user_id = await register(services)

    result = await _answer(services, user_id, {RENT: money(78_000), "housing.type": code("rental")})

    rent, housing = await read_facts(services, user_id)
    assert rent == Fact(
        id=rent.id,
        user_id=user_id,
        key=RENT,
        value=MoneyValue(value=Money(cents=78_000)),
        status=FactStatus.CONFIRMED,
        source_type=ProvenanceKind.USER,
        created_at=NOW,
        updated_at=NOW,
        origin_event_id=result.event_id,
    )
    assert (housing.key, housing.value) == ("housing.type", CodeValue(value="rental"))
    assert housing.status is FactStatus.CONFIRMED
    assert result.objects == (_fact_ref(rent), _fact_ref(housing))
    assert await read_findings(services, user_id) == []


@pytest.mark.parametrize("kind", [ActorKind.USER, ActorKind.AGENT])
async def test_writes_one_event_with_the_callers_actor(
    services: CommandServices, kind: ActorKind
) -> None:
    user_id = await register(services)
    actor = Actor.user(user_id) if kind is ActorKind.USER else AGENT

    result = await _answer(services, user_id, {RENT: money(78_000)}, actor)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", "answer_onboarding"]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (actor.kind, actor.id)


async def test_answering_again_supersedes_the_earlier_fact(services: CommandServices) -> None:
    user_id = await register(services)
    await _answer(services, user_id, {RENT: money(78_000), "household.adults": integer(1)})
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _answer(services, user_id, {RENT: money(80_000)})

    earlier, adults, current = await read_facts(services, user_id)
    assert (earlier.status, earlier.valid_to) == (FactStatus.SUPERSEDED, TODAY)
    assert (earlier.updated_at, earlier.created_at) == (LATER, NOW)
    assert earlier.value == MoneyValue(value=Money(cents=78_000))
    assert current.status is FactStatus.CONFIRMED
    assert current.value == MoneyValue(value=Money(cents=80_000))
    assert current.supersedes_id == earlier.id
    assert (adults.status, adults.updated_at) == (FactStatus.CONFIRMED, NOW)
    assert result.objects == (_fact_ref(earlier), _fact_ref(current))


async def test_answer_that_started_before_the_earlier_fact_was_written(
    services: CommandServices,
) -> None:
    # Two requests race for the user lock and the later-started one wins: the loser then
    # supersedes a fact that is newer than its own timestamp.
    user_id = await register(services)
    services.clock.value = LATER  # type: ignore[attr-defined]
    await _answer(services, user_id, {RENT: money(80_000)})
    services.clock.value = NOW  # type: ignore[attr-defined]

    await _answer(services, user_id, {RENT: money(78_000)})

    earlier, current = await read_facts(services, user_id)
    assert (earlier.status, earlier.created_at, earlier.updated_at) == (
        FactStatus.SUPERSEDED,
        LATER,
        LATER,
    )
    assert (current.status, current.created_at) == (FactStatus.CONFIRMED, NOW)
    assert current.supersedes_id == earlier.id


async def test_superseded_facts_end_on_the_helsinki_date(services: CommandServices) -> None:
    user_id = await register(services)
    await seed_fact(services, user_id, FactStatus.CONFIRMED)
    # 00:30 on 30 September in Helsinki.
    services.clock.value = datetime(2026, 9, 29, 21, 30, tzinfo=UTC)  # type: ignore[attr-defined]

    await _answer(services, user_id, {RENT: money(80_000)})

    earlier, _ = await read_facts(services, user_id)
    assert earlier.valid_to == date(2026, 9, 30)


@pytest.mark.parametrize(
    ("valid_from", "valid_to", "expected"),
    [
        (None, None, TODAY),
        (date(2026, 5, 1), None, TODAY),
        (None, date(2026, 12, 31), TODAY),
        # Already over: the end stays where it was.
        (date(2026, 1, 1), date(2026, 6, 30), date(2026, 6, 30)),
        # Not valid yet: ends on the day it would have started.
        (date(2026, 11, 1), None, date(2026, 11, 1)),
        (date(2026, 11, 1), date(2026, 12, 31), date(2026, 11, 1)),
    ],
)
async def test_end_of_a_superseded_fact(
    services: CommandServices, valid_from: date | None, valid_to: date | None, expected: date
) -> None:
    user_id = await register(services)
    await seed_fact(
        services, user_id, FactStatus.CONFIRMED, valid_from=valid_from, valid_to=valid_to
    )

    await _answer(services, user_id, {RENT: money(80_000)})

    earlier, current = await read_facts(services, user_id)
    assert (earlier.valid_from, earlier.valid_to) == (valid_from, expected)
    assert (current.valid_from, current.valid_to) == (None, None)


async def test_agent_answers_become_proposed_facts_with_a_finding_each(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    confirmed = await seed_fact(services, user_id, FactStatus.CONFIRMED)

    result = await _answer(
        services, user_id, {RENT: money(80_000), "household.adults": integer(2)}, AGENT
    )

    unchanged, *proposed = await read_facts(services, user_id)
    assert unchanged == confirmed
    assert [(fact.key, fact.status) for fact in proposed] == [
        (RENT, FactStatus.PROPOSED),
        ("household.adults", FactStatus.PROPOSED),
    ]
    for fact in proposed:
        assert fact.source_type is ProvenanceKind.USER
        assert fact.supersedes_id is None
        assert fact.origin_event_id == result.event_id
    findings = await read_findings(services, user_id)
    assert [finding.payload for finding in findings] == [
        AgentProposalPayload(
            agent="onboarding", command="confirm_fact", input={"fact_id": str(fact.id)}
        )
        for fact in proposed
    ]
    for finding, fact in zip(findings, proposed, strict=True):
        assert finding.kind is FindingKind.AGENT_PROPOSAL
        assert finding.status is FindingStatus.NEW
        assert finding.related_objects == (ObjectRef(type=ObjectType.FACT, id=fact.id),)
        assert finding.origin_event_id == result.event_id
    assert result.objects == (
        _fact_ref(proposed[0]),
        ResultRef(type=ObjectType.FINDING, id=findings[0].id, status="new"),
        _fact_ref(proposed[1]),
        ResultRef(type=ObjectType.FINDING, id=findings[1].id, status="new"),
    )


async def test_user_answer_replaces_open_proposals_and_clears_their_findings(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _answer(services, user_id, {RENT: money(76_000)}, AGENT)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _answer(services, user_id, {RENT: money(78_000)})

    proposal, answer = await read_facts(services, user_id)
    assert (proposal.status, proposal.valid_to) == (FactStatus.SUPERSEDED, TODAY)
    assert answer.status is FactStatus.CONFIRMED
    # Only a fact the user had confirmed counts as replaced.
    assert answer.supersedes_id is None
    (finding,) = await read_findings(services, user_id)
    assert (finding.status, finding.updated_at) == (FindingStatus.DISMISSED, LATER)
    assert result.objects == (
        _fact_ref(proposal),
        ResultRef(type=ObjectType.FINDING, id=finding.id, status="dismissed"),
        _fact_ref(answer),
    )


@pytest.mark.parametrize(
    "input",
    [
        {},
        {"answers": []},
        # The value's type must be the key's type.
        {"answers": [{"key": RENT, "value": integer(780)}]},
        {"answers": [{"key": "household.adults", "value": money(1)}]},
        {"answers": [{"key": "housing.moat_depth", "value": integer(1)}]},
        {"answers": [{"key": "housing.type", "value": code("castle")}]},
        {"answers": [{"key": RENT, "value": money(-1)}]},
        {"answers": [{"key": RENT, "value": money(780.5)}]},
        {"answers": [{"key": RENT, "value": 78_000}]},
        {"answers": [{"key": RENT, "value": money(1)}, {"key": RENT, "value": money(2)}]},
        {"answers": [{"key": RENT, "value": money(1), "valid_from": "2026-01-01"}]},
        # A monthly income needs its month, which onboarding doesn't ask (ADR-0016).
        {"answers": [{"key": "income.other_monthly", "value": money(1)}]},
        {"answers": [{"key": RENT, "value": money(1)}], "note": "x"},
    ],
)
async def test_invalid_input(services: CommandServices, input: dict[str, Any]) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await _dispatch(services, user_id, input)
    assert await read_facts(services, user_id) == []


async def test_system_actor_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await _answer(services, user_id, {RENT: money(78_000)}, Actor.system("test_job"))
    assert await read_facts(services, user_id) == []


async def test_unknown_user(services: CommandServices) -> None:
    with pytest.raises(ObjectNotFoundError):
        await _answer(services, new_id(), {RENT: money(78_000)})


async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    input = {"answers": [{"key": RENT, "value": money(78_000)}]}
    key = new_id()
    first = await _dispatch(services, user_id, input, key=key)

    again = await _dispatch(services, user_id, input, key=key)

    assert again == first.evolve(replayed=True)
    assert len(await read_facts(services, user_id)) == 1
    assert len(await read_events(services, user_id)) == 2


async def test_recomputation_is_requested_for_a_users_answers_only(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)

    await _answer(services, user_id, {RENT: money(76_000)}, AGENT)
    assert recomputations == []
    with pytest.raises(InvalidInputError):
        await _answer(services, user_id, {RENT: integer(1)})
    assert recomputations == []

    await _answer(services, user_id, {RENT: money(78_000)})
    assert recomputations == [user_id]
