"""accept_finding and dismiss_finding: how a user clears the findings inbox (user only).

Accepting an agent's proposal runs its follow-up command as the user in the same transaction.
"""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_deadlines,
    read_events,
    read_facts,
    read_findings,
    read_notifications,
    register,
    seed_deadline,
    seed_fact,
    seed_finding,
    seed_proposal,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    ProposalOutdatedError,
    TransitionNotAllowedError,
    UnknownCommandError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import (
    AgentProposalPayload,
    DeadlineFoundPayload,
    PossibleEntitlementPayload,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FactStatus, FindingStatus

COMMANDS = ["accept_finding", "dismiss_finding"]
LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("test_agent")
# A finding that proposes no command: accepting it only takes it out of the inbox.
ENTITLEMENT = PossibleEntitlementPayload(
    benefit_code=BenefitCode.TOIMEENTULOTUKI, rules_version="rules-v0"
)

_N, _A, _D = FindingStatus.NEW, FindingStatus.ACCEPTED, FindingStatus.DISMISSED
# Command, the finding's status before, and its status after; None where the command is refused.
TRANSITIONS: list[tuple[str, FindingStatus, FindingStatus | None]] = [
    ("accept_finding", _N, _A),
    ("accept_finding", _A, None),
    ("accept_finding", _D, None),
    ("dismiss_finding", _N, _D),
    ("dismiss_finding", _A, None),
    ("dismiss_finding", _D, None),
]


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    finding_id: UUID,
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        {"finding_id": str(finding_id)},
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


async def _agent(
    services: CommandServices, user_id: UUID, command: str, input: dict[str, Any]
) -> ResultRef:
    """An agent's call to a `propose` command; returns the finding it left in the inbox."""
    result = await dispatch(
        services, command, input, actor=AGENT, user_id=user_id, idempotency_key=new_id()
    )
    return result.objects[-1]


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


# --- Both commands --------------------------------------------------------------------------


def test_the_table_covers_every_status_for_every_command() -> None:
    assert {(command, before) for command, before, _ in TRANSITIONS} == {
        (command, status) for command in COMMANDS for status in FindingStatus
    }


@pytest.mark.parametrize(("command", "before", "after"), TRANSITIONS)
async def test_transitions(
    services: CommandServices, command: str, before: FindingStatus, after: FindingStatus | None
) -> None:
    user_id = await register(services)
    finding = await seed_finding(services, user_id, ENTITLEMENT, status=before)
    services.clock.value = LATER  # type: ignore[attr-defined]

    if after is None:
        with pytest.raises(TransitionNotAllowedError):
            await _run(services, command, user_id, finding.id)
        assert await read_findings(services, user_id) == [finding]
        assert await _commands(services, user_id) == ["register_user"]
        return

    result = await _run(services, command, user_id, finding.id)

    changed = finding.evolve(status=after, updated_at=LATER)
    assert await read_findings(services, user_id) == [changed]
    assert result.objects == (_finding_ref(changed),)


@pytest.mark.parametrize("command", COMMANDS)
async def test_another_users_finding_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_finding(services, other_id, ENTITLEMENT)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, foreign.id)

    assert await read_findings(services, other_id) == [foreign]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", COMMANDS)
async def test_unknown_finding_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, new_id())


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("actor", [AGENT, Actor.system("test_job")])
async def test_only_the_user_clears_the_inbox(
    services: CommandServices, command: str, actor: Actor
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, command, user_id, proposal.id, actor=actor)

    assert await read_findings(services, user_id) == [proposal]
    assert await read_facts(services, user_id) == [fact]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", COMMANDS)
async def test_writes_one_user_event(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    finding = await seed_finding(services, user_id, ENTITLEMENT)

    result = await _run(services, command, user_id, finding.id)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", command]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.USER, str(user_id))


@pytest.mark.parametrize("command", COMMANDS)
async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    finding = await seed_finding(services, user_id, ENTITLEMENT)
    key = new_id()
    first = await _run(services, command, user_id, finding.id, key=key)
    findings = await read_findings(services, user_id)

    again = await _run(services, command, user_id, finding.id, key=key)

    assert again == first.evolve(replayed=True)
    assert await read_findings(services, user_id) == findings
    assert await _commands(services, user_id) == ["register_user", command]


@pytest.mark.parametrize("command", COMMANDS)
async def test_a_command_that_started_before_its_rows_were_written_still_applies(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)
    services.clock.value = NOW - timedelta(seconds=1)  # type: ignore[attr-defined]

    await _run(services, command, user_id, proposal.id)

    (finding,) = await read_findings(services, user_id)
    (stored,) = await read_facts(services, user_id)
    assert finding.status is not FindingStatus.NEW
    # Timestamps never run backwards.
    assert (finding.updated_at, stored.updated_at) == (proposal.updated_at, fact.updated_at)


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize(
    "input", [{}, {"finding_id": "not-a-uuid"}, {"finding_id": str(new_id()), "note": "x"}]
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


@pytest.mark.parametrize("command", COMMANDS)
async def test_a_deadline_found_finding_leaves_its_deadline_alone(
    services: CommandServices, command: str
) -> None:
    # The inbox card's buttons call track_deadline and dismiss_deadline; the finding commands
    # only say what happens to the finding.
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    found = await seed_finding(
        services,
        user_id,
        DeadlineFoundPayload(deadline=about, due_date=date(2026, 10, 23)),
        related=[about],
    )

    result = await _run(services, command, user_id, found.id)

    assert await read_deadlines(services, user_id) == [deadline]
    assert [ref.type for ref in result.objects] == [ObjectType.FINDING]
    assert await _commands(services, user_id) == ["register_user", command]


# --- accept_finding: an agent's proposal ----------------------------------------------------


async def test_accepting_the_proposal_for_an_agents_fact_confirms_it(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)
    current = await seed_fact(services, user_id, FactStatus.CONFIRMED)
    answer = {"key": current.key, "value": {"type": "money", "value": {"cents": 80_000}}}
    proposal = await _agent(services, user_id, "answer_onboarding", {"answers": [answer]})
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "accept_finding", user_id, proposal.id)

    replaced, confirmed = await read_facts(services, user_id)
    assert (replaced.id, replaced.status) == (current.id, FactStatus.SUPERSEDED)
    assert (confirmed.status, confirmed.supersedes_id) == (FactStatus.CONFIRMED, current.id)
    (finding,) = await read_findings(services, user_id)
    assert (finding.id, finding.status, finding.updated_at) == (proposal.id, _A, LATER)

    # Two events, the follow-up command's own one included, tied by the correlation id.
    agents, accepted, followed_up = (await read_events(services, user_id))[1:]
    assert [agents.command, accepted.command, followed_up.command] == [
        "answer_onboarding",
        "accept_finding",
        "confirm_fact",
    ]
    assert accepted.id == result.event_id
    assert accepted.correlation_id == followed_up.correlation_id != agents.correlation_id
    assert accepted.idempotency_key != followed_up.idempotency_key
    for event in (accepted, followed_up):
        assert (event.actor_kind, event.actor_id) == (ActorKind.USER, str(user_id))

    # The finding appears once; what the follow-up changed is in both results.
    changed = (
        ResultRef(type=ObjectType.FACT, id=replaced.id, status="superseded"),
        ResultRef(type=ObjectType.FACT, id=confirmed.id, status="confirmed"),
    )
    assert followed_up.result == changed
    assert result.objects == (_finding_ref(finding), *changed)
    assert recomputations == [user_id]


@pytest.mark.parametrize(
    ("command", "after", "found_outcome"),
    [
        ("track_deadline", DeadlineStatus.TRACKED, _A),
        ("dismiss_deadline", DeadlineStatus.DISMISSED, _D),
    ],
)
async def test_accepting_a_deadline_proposal_runs_it(
    services: CommandServices, command: str, after: DeadlineStatus, found_outcome: FindingStatus
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    found = await seed_finding(
        services,
        user_id,
        DeadlineFoundPayload(deadline=about, due_date=deadline.due_date),
        related=[about],
    )
    proposal = await _agent(services, user_id, command, {"deadline_id": str(deadline.id)})
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "accept_finding", user_id, proposal.id)

    changed = deadline.evolve(status=after, updated_at=LATER)
    assert await read_deadlines(services, user_id) == [changed]
    # The deadline's own card leaves the inbox with it.
    card, accepted = await read_findings(services, user_id)
    assert card == found.evolve(status=found_outcome, updated_at=LATER)
    assert (accepted.id, accepted.status) == (proposal.id, _A)
    parent, child = (await read_events(services, user_id))[2:]
    assert [parent.command, child.command] == ["accept_finding", command]
    assert parent.correlation_id == child.correlation_id
    # Tracking schedules the deadline's reminders, dismissing has none to cancel (task 4.6).
    reminders = [
        ResultRef(type=ObjectType.NOTIFICATION, id=n.id, status=n.status.value)
        for n in await read_notifications(services, user_id)
    ]
    assert len(reminders) == (8 if after is DeadlineStatus.TRACKED else 0)
    assert result.objects == (
        _finding_ref(accepted),
        ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status=after.value),
        _finding_ref(card),
        *reminders,
    )


async def test_replaying_an_accepted_proposal_runs_nothing_again(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)
    key = new_id()
    first = await _run(services, "accept_finding", user_id, proposal.id, key=key)
    facts = await read_facts(services, user_id)

    again = await _run(services, "accept_finding", user_id, proposal.id, key=key)

    assert again == first.evolve(replayed=True)
    assert await read_facts(services, user_id) == facts
    assert await _commands(services, user_id) == ["register_user", "accept_finding", "confirm_fact"]
    assert recomputations == [user_id]


async def _resolved_fact(services: CommandServices, user_id: UUID) -> AgentProposalPayload:
    fact = await seed_fact(services, user_id, FactStatus.DISMISSED)
    return _follow_up("confirm_fact", {"fact_id": str(fact.id)})


def _follow_up(command: str, input: dict[str, Any]) -> AgentProposalPayload:
    return AgentProposalPayload(agent="test_agent", command=command, input=input)


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        # The fact was resolved without closing the proposal.
        (_resolved_fact, TransitionNotAllowedError),
        (_follow_up("confirm_fact", {"fact_id": str(new_id())}), ObjectNotFoundError),
        (_follow_up("confirm_fact", {"fact": "TEST"}), InvalidInputError),
        (_follow_up("no_such_command", {}), UnknownCommandError),
        # Accepting a finding never runs a command the user couldn't call directly.
        (_follow_up("register_user", {"keycloak_sub": "TEST-accepted"}), ActorNotPermittedError),
    ],
)
async def test_a_failing_follow_up_leaves_the_proposal_in_the_inbox(
    services: CommandServices, payload: Any, error: type[CommandError]
) -> None:
    user_id = await register(services)
    if not isinstance(payload, AgentProposalPayload):
        payload = await payload(services, user_id)
    proposal = await seed_finding(services, user_id, payload)

    # One answer however the follow-up was refused: the proposal no longer fits (task 7.7).
    with pytest.raises(ProposalOutdatedError) as refused:
        await _run(services, "accept_finding", user_id, proposal.id)

    assert refused.value.code == "proposal_outdated"
    assert isinstance(refused.value.__cause__, error)

    assert await read_findings(services, user_id) == [proposal]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", ["confirm_fact", "track_deadline"])
async def test_a_proposal_cannot_reach_another_users_object(
    services: CommandServices, command: str
) -> None:
    # The follow-up runs for the accepting user, whatever id the stored proposal names.
    user_id = await register(services)
    other_id = await register(services)
    foreign: Any
    if command == "confirm_fact":
        foreign = await seed_fact(services, other_id)
        input, read = {"fact_id": str(foreign.id)}, read_facts
    else:
        foreign = await seed_deadline(services, other_id)
        input, read = {"deadline_id": str(foreign.id)}, read_deadlines
    proposal = await seed_finding(services, user_id, _follow_up(command, input))

    with pytest.raises(ProposalOutdatedError) as refused:
        await _run(services, "accept_finding", user_id, proposal.id)

    assert isinstance(refused.value.__cause__, ObjectNotFoundError)

    assert await read(services, other_id) == [foreign]
    assert await read_findings(services, user_id) == [proposal]
    assert await _commands(services, user_id) == ["register_user"]
    assert await _commands(services, other_id) == ["register_user"]


# --- dismiss_finding ------------------------------------------------------------------------


async def test_dismissing_a_proposal_runs_no_follow_up(
    services: CommandServices, recomputations: list[UUID]
) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, "dismiss_finding", user_id, proposal.id)

    # The fact stays proposed: the user can still resolve it in their file.
    assert await read_facts(services, user_id) == [fact]
    dismissed = proposal.evolve(status=_D, updated_at=LATER)
    assert await read_findings(services, user_id) == [dismissed]
    assert result.objects == (_finding_ref(dismissed),)
    assert await _commands(services, user_id) == ["register_user", "dismiss_finding"]
    assert recomputations == []
