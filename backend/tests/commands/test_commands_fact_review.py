"""confirm_fact, correct_fact and dismiss_fact: how a user resolves facts (user only)."""

from datetime import date, timedelta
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
    seed_proposal,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact, Finding
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus
from raindeer.domain.values import CodeValue, Money, MoneyValue

COMMANDS = ["confirm_fact", "correct_fact", "dismiss_fact"]
TODAY = date(2026, 9, 29)
LATER = NOW + timedelta(minutes=5)
NEW_RENT = {"type": "money", "value": {"cents": 80_000}}

_P, _C, _D, _S = (
    FactStatus.PROPOSED,
    FactStatus.CONFIRMED,
    FactStatus.DISMISSED,
    FactStatus.SUPERSEDED,
)
# Command, the fact's status before, and its status after; None where the command is refused.
TRANSITIONS: list[tuple[str, FactStatus, FactStatus | None]] = [
    ("confirm_fact", _P, _C),
    ("confirm_fact", _C, None),
    ("confirm_fact", _D, None),
    ("confirm_fact", _S, None),
    ("correct_fact", _P, _S),
    ("correct_fact", _C, _S),
    ("correct_fact", _D, None),
    ("correct_fact", _S, None),
    ("dismiss_fact", _P, _D),
    ("dismiss_fact", _C, None),
    ("dismiss_fact", _D, None),
    ("dismiss_fact", _S, None),
]


def _input(command: str, fact_id: UUID, value: dict[str, Any] | None = None) -> dict[str, Any]:
    if command == "correct_fact":
        return {"fact_id": str(fact_id), "value": value or NEW_RENT}
    return {"fact_id": str(fact_id)}


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    fact_id: UUID,
    *,
    value: dict[str, Any] | None = None,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        _input(command, fact_id, value),
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _fact_ref(fact: Fact) -> ResultRef:
    return ResultRef(type=ObjectType.FACT, id=fact.id, status=fact.status.value)


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


# --- All three commands ---------------------------------------------------------------------


def test_the_table_covers_every_status_for_every_command() -> None:
    assert {(command, before) for command, before, _ in TRANSITIONS} == {
        (command, status) for command in COMMANDS for status in FactStatus
    }


@pytest.mark.parametrize(("command", "before", "after"), TRANSITIONS)
async def test_transitions(
    services: CommandServices, command: str, before: FactStatus, after: FactStatus | None
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id, before)
    services.clock.value = LATER  # type: ignore[attr-defined]

    if after is None:
        with pytest.raises(TransitionNotAllowedError):
            await _run(services, command, user_id, fact.id)
        assert await read_facts(services, user_id) == [fact]
        assert await _commands(services, user_id) == ["register_user"]
        return

    result = await _run(services, command, user_id, fact.id)

    stored = (await read_facts(services, user_id))[0]
    assert (stored.id, stored.status, stored.updated_at) == (fact.id, after, LATER)
    assert _fact_ref(stored) in result.objects


@pytest.mark.parametrize("command", COMMANDS)
async def test_another_users_fact_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_fact(services, other_id)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, foreign.id)

    assert await read_facts(services, other_id) == [foreign]
    assert await read_facts(services, user_id) == []
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", COMMANDS)
async def test_unknown_fact_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, new_id())


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.system("test_job")])
async def test_only_the_user_resolves_facts(
    services: CommandServices, command: str, actor: Actor
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, command, user_id, fact.id, actor=actor)

    assert await read_facts(services, user_id) == [fact]
    assert await read_findings(services, user_id) == []


@pytest.mark.parametrize("command", COMMANDS)
async def test_writes_one_user_event(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)

    result = await _run(services, command, user_id, fact.id)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", command]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.USER, str(user_id))


@pytest.mark.parametrize("command", COMMANDS)
async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    key = new_id()
    first = await _run(services, command, user_id, fact.id, key=key)
    facts = await read_facts(services, user_id)

    again = await _run(services, command, user_id, fact.id, key=key)

    assert again == first.evolve(replayed=True)
    assert await read_facts(services, user_id) == facts
    assert await _commands(services, user_id) == ["register_user", command]


@pytest.mark.parametrize("command", COMMANDS)
async def test_recomputation_is_requested_after_a_successful_command(
    services: CommandServices, recomputations: list[UUID], command: str
) -> None:
    user_id = await register(services)
    done = await seed_fact(services, user_id, FactStatus.DISMISSED)
    fact = await seed_fact(services, user_id)

    with pytest.raises(TransitionNotAllowedError):
        await _run(services, command, user_id, done.id)
    assert recomputations == []

    await _run(services, command, user_id, fact.id)
    assert recomputations == [user_id]


@pytest.mark.parametrize(
    ("command", "outcome"),
    [
        ("confirm_fact", FindingStatus.ACCEPTED),
        ("correct_fact", FindingStatus.DISMISSED),
        ("dismiss_fact", FindingStatus.DISMISSED),
    ],
)
async def test_the_agents_proposal_leaves_the_inbox(
    services: CommandServices, command: str, outcome: FindingStatus
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    other_fact = await seed_fact(services, user_id, key="housing.utilities_monthly")
    proposal = await seed_proposal(services, user_id, fact.id)
    # Not proposals to confirm this fact: another command, and another fact.
    about_something_else = await seed_proposal(services, user_id, fact.id, command="note")
    for_another_fact = await seed_proposal(services, user_id, other_fact.id)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, command, user_id, fact.id)

    closed, *untouched = await read_findings(services, user_id)
    assert closed == proposal.evolve(status=outcome, updated_at=LATER)
    assert untouched == [about_something_else, for_another_fact]
    assert _finding_ref(closed) in result.objects
    assert len([ref for ref in result.objects if ref.type is ObjectType.FINDING]) == 1


@pytest.mark.parametrize("command", COMMANDS)
async def test_a_command_that_started_before_its_rows_were_written_still_applies(
    services: CommandServices, command: str
) -> None:
    # A command takes its time before it waits for the user lock, so the rows it then finds
    # can be newer than the command itself.
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)
    services.clock.value = NOW - timedelta(seconds=1)  # type: ignore[attr-defined]

    await _run(services, command, user_id, fact.id)

    stored = (await read_facts(services, user_id))[0]
    (finding,) = await read_findings(services, user_id)
    assert stored.status is not FactStatus.PROPOSED
    assert finding.status is not FindingStatus.NEW
    # Timestamps never run backwards.
    assert (stored.updated_at, finding.updated_at) == (fact.updated_at, proposal.updated_at)


# --- confirm_fact ---------------------------------------------------------------------------


async def test_confirming_keeps_the_fact_as_proposed(services: CommandServices) -> None:
    user_id = await register(services)
    fact = await seed_fact(
        services,
        user_id,
        source_type=ProvenanceKind.ESTIMATED,
        valid_from=date(2026, 5, 1),
    )
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "confirm_fact", user_id, fact.id)

    (stored,) = await read_facts(services, user_id)
    assert stored == fact.evolve(status=FactStatus.CONFIRMED, updated_at=LATER)
    assert result.objects == (_fact_ref(stored),)


async def test_confirming_replaces_the_keys_confirmed_fact(services: CommandServices) -> None:
    user_id = await register(services)
    current = await seed_fact(services, user_id, FactStatus.CONFIRMED, valid_from=date(2026, 5, 1))
    utilities = await seed_fact(
        services, user_id, FactStatus.CONFIRMED, key="housing.utilities_monthly"
    )
    proposed = await seed_fact(services, user_id)
    another_proposal = await seed_fact(services, user_id)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "confirm_fact", user_id, proposed.id)

    facts = await read_facts(services, user_id)
    replaced = current.evolve(status=FactStatus.SUPERSEDED, valid_to=TODAY, updated_at=LATER)
    confirmed = proposed.evolve(
        status=FactStatus.CONFIRMED, supersedes_id=current.id, updated_at=LATER
    )
    assert facts == [replaced, utilities, confirmed, another_proposal]
    assert result.objects == (_fact_ref(replaced), _fact_ref(confirmed))


async def test_confirming_keeps_an_earlier_pointer_when_nothing_is_replaced(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    earlier = await seed_fact(services, user_id, FactStatus.SUPERSEDED)
    proposed = await seed_fact(services, user_id, supersedes_id=earlier.id)

    await _run(services, "confirm_fact", user_id, proposed.id)

    _, confirmed = await read_facts(services, user_id)
    assert (confirmed.status, confirmed.supersedes_id) == (FactStatus.CONFIRMED, earlier.id)


# --- Periodic keys: one confirmed fact per key and month (ADR-0016) --------------------------

INCOME = "income.earned_monthly_gross"
AUGUST = {"valid_from": date(2026, 8, 1), "valid_to": date(2026, 8, 31)}
SEPTEMBER = {"valid_from": date(2026, 9, 1), "valid_to": date(2026, 9, 30)}
NEW_INCOME = {"type": "money", "value": {"cents": 130_000}}


async def _seed_income(
    services: CommandServices, user_id: UUID, status: FactStatus, month: dict[str, date]
) -> Fact:
    return await seed_fact(
        services,
        user_id,
        status,
        key=INCOME,
        value=MoneyValue(value=Money(cents=120_000)),
        source_type=ProvenanceKind.DOCUMENT,
        source_id=new_id(),
        **month,
    )


async def test_confirmed_incomes_for_different_months_coexist(services: CommandServices) -> None:
    user_id = await register(services)
    august = await _seed_income(services, user_id, FactStatus.CONFIRMED, AUGUST)
    september = await _seed_income(services, user_id, FactStatus.PROPOSED, SEPTEMBER)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "confirm_fact", user_id, september.id)

    confirmed = september.evolve(status=FactStatus.CONFIRMED, updated_at=LATER)
    assert await read_facts(services, user_id) == [august, confirmed]
    assert result.objects == (_fact_ref(confirmed),)


async def test_confirming_replaces_only_the_same_months_income(services: CommandServices) -> None:
    user_id = await register(services)
    august = await _seed_income(services, user_id, FactStatus.CONFIRMED, AUGUST)
    september = await _seed_income(services, user_id, FactStatus.CONFIRMED, SEPTEMBER)
    proposed = await _seed_income(services, user_id, FactStatus.PROPOSED, AUGUST)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "confirm_fact", user_id, proposed.id)

    # A month's income stays that month's: superseding keeps its validity.
    replaced = august.evolve(status=FactStatus.SUPERSEDED, updated_at=LATER)
    confirmed = proposed.evolve(
        status=FactStatus.CONFIRMED, supersedes_id=august.id, updated_at=LATER
    )
    assert await read_facts(services, user_id) == [replaced, september, confirmed]
    assert result.objects == (_fact_ref(replaced), _fact_ref(confirmed))


async def test_correcting_an_income_keeps_its_month(services: CommandServices) -> None:
    user_id = await register(services)
    august = await _seed_income(services, user_id, FactStatus.CONFIRMED, AUGUST)
    september = await _seed_income(services, user_id, FactStatus.CONFIRMED, SEPTEMBER)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "correct_fact", user_id, august.id, value=NEW_INCOME)

    superseded, kept, corrected = await read_facts(services, user_id)
    assert superseded == august.evolve(status=FactStatus.SUPERSEDED, updated_at=LATER)
    assert kept == september
    assert (corrected.valid_from, corrected.valid_to) == (date(2026, 8, 1), date(2026, 8, 31))
    assert corrected.value == MoneyValue(value=Money(cents=130_000))
    assert (corrected.status, corrected.supersedes_id) == (FactStatus.CONFIRMED, august.id)
    assert result.objects == (_fact_ref(superseded), _fact_ref(corrected))


async def test_correcting_a_proposed_income_replaces_that_months_confirmed_one(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    august = await _seed_income(services, user_id, FactStatus.CONFIRMED, AUGUST)
    september = await _seed_income(services, user_id, FactStatus.CONFIRMED, SEPTEMBER)
    proposed = await _seed_income(services, user_id, FactStatus.PROPOSED, SEPTEMBER)

    await _run(services, "correct_fact", user_id, proposed.id, value=NEW_INCOME)

    facts = {fact.id: fact for fact in await read_facts(services, user_id)}
    assert facts[august.id] == august
    assert facts[september.id].status is FactStatus.SUPERSEDED
    assert facts[proposed.id].status is FactStatus.SUPERSEDED
    confirmed = [fact for fact in facts.values() if fact.status is FactStatus.CONFIRMED]
    assert sorted(fact.valid_from for fact in confirmed if fact.valid_from) == [
        date(2026, 8, 1),
        date(2026, 9, 1),
    ]


# --- correct_fact ---------------------------------------------------------------------------


async def test_correcting_supersedes_the_fact_and_adds_the_users_value(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    document_id = new_id()
    old = await seed_fact(
        services,
        user_id,
        FactStatus.CONFIRMED,
        source_type=ProvenanceKind.DOCUMENT,
        source_id=document_id,
        valid_from=date(2026, 5, 1),
    )
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "correct_fact", user_id, old.id)

    superseded, corrected = await read_facts(services, user_id)
    assert superseded == old.evolve(status=FactStatus.SUPERSEDED, valid_to=TODAY, updated_at=LATER)
    assert corrected == Fact(
        id=corrected.id,
        user_id=user_id,
        key=old.key,
        value=MoneyValue(value=Money(cents=80_000)),
        valid_from=date(2026, 5, 1),
        status=FactStatus.CONFIRMED,
        source_type=ProvenanceKind.USER,
        supersedes_id=old.id,
        created_at=LATER,
        updated_at=LATER,
        origin_event_id=result.event_id,
    )
    assert result.objects == (_fact_ref(superseded), _fact_ref(corrected))


async def test_correcting_a_proposed_fact_also_replaces_the_confirmed_one(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    current = await seed_fact(services, user_id, FactStatus.CONFIRMED)
    proposed = await seed_fact(services, user_id)

    result = await _run(services, "correct_fact", user_id, proposed.id)

    was_current, was_proposed, corrected = await read_facts(services, user_id)
    assert (was_current.id, was_current.status) == (current.id, FactStatus.SUPERSEDED)
    assert (was_proposed.id, was_proposed.status) == (proposed.id, FactStatus.SUPERSEDED)
    assert (was_current.valid_to, was_proposed.valid_to) == (TODAY, TODAY)
    assert (corrected.status, corrected.supersedes_id) == (FactStatus.CONFIRMED, proposed.id)
    assert result.objects == (
        _fact_ref(was_proposed),
        _fact_ref(was_current),
        _fact_ref(corrected),
    )


@pytest.mark.parametrize(
    ("fields", "value"),
    [
        ({}, {"type": "integer", "value": 800}),
        ({}, {"type": "money", "value": {"cents": -1}}),
        (
            {"key": "housing.type", "value": CodeValue(value="rental")},
            {"type": "code", "value": "castle"},
        ),
    ],
)
async def test_correction_must_fit_the_facts_key(
    services: CommandServices, fields: dict[str, Any], value: dict[str, Any]
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id, FactStatus.CONFIRMED, **fields)

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "correct_fact", user_id, fact.id, value=value)

    assert refused.value.errors == [{"loc": ["value"], "type": "value_error"}]
    assert await read_facts(services, user_id) == [fact]
    assert await _commands(services, user_id) == ["register_user"]


async def test_ownership_is_checked_before_the_value(services: CommandServices) -> None:
    user_id = await register(services)
    foreign = await seed_fact(services, await register(services))
    with pytest.raises(ObjectNotFoundError):
        await _run(
            services, "correct_fact", user_id, foreign.id, value={"type": "integer", "value": 1}
        )


@pytest.mark.parametrize(
    "input",
    [
        {},
        {"fact_id": "not-a-uuid", "value": NEW_RENT},
        {"fact_id": str(new_id())},
        {"fact_id": str(new_id()), "value": 80_000},
        {"fact_id": str(new_id()), "value": NEW_RENT, "key": "housing.rent_monthly"},
    ],
)
async def test_correct_fact_invalid_input(services: CommandServices, input: dict[str, Any]) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await dispatch(
            services,
            "correct_fact",
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )


# --- dismiss_fact ---------------------------------------------------------------------------


async def test_dismissing_changes_only_the_status(services: CommandServices) -> None:
    user_id = await register(services)
    current = await seed_fact(services, user_id, FactStatus.CONFIRMED)
    fact = await seed_fact(services, user_id, valid_from=date(2026, 5, 1))
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "dismiss_fact", user_id, fact.id)

    assert await read_facts(services, user_id) == [
        current,
        fact.evolve(status=FactStatus.DISMISSED, updated_at=LATER),
    ]
    assert result.objects == (
        ResultRef(type=ObjectType.FACT, id=fact.id, status=FactStatus.DISMISSED.value),
    )


@pytest.mark.parametrize("command", ["confirm_fact", "dismiss_fact"])
@pytest.mark.parametrize(
    "input", [{}, {"fact_id": "not-a-uuid"}, {"fact_id": str(new_id()), "value": NEW_RENT}]
)
async def test_invalid_input(
    services: CommandServices, command: str, input: dict[str, Any]
) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await dispatch(
            services,
            command,
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
