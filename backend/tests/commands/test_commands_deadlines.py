"""track_deadline, dismiss_deadline and complete_deadline.

A user's call changes the deadline and clears its findings from the inbox; an agent may only
propose tracking or dismissing, and may not complete.
"""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    read_deadlines,
    read_events,
    read_findings,
    read_notifications,
    register,
    seed_deadline,
    seed_finding,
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
from raindeer.domain.findings import AgentProposalPayload, DeadlineFoundPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Deadline, Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FindingStatus

COMMANDS = ["track_deadline", "dismiss_deadline", "complete_deadline"]
# The commands an agent may propose; completing is the user's alone.
PROPOSABLE = ["track_deadline", "dismiss_deadline"]
LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("test_agent")

_P, _T, _X, _D, _M = (
    DeadlineStatus.PROPOSED,
    DeadlineStatus.TRACKED,
    DeadlineStatus.DISMISSED,
    DeadlineStatus.DONE,
    DeadlineStatus.MISSED,
)
# Command, the deadline's status before, and its status after; None where the command is refused.
TRANSITIONS: list[tuple[str, DeadlineStatus, DeadlineStatus | None]] = [
    ("track_deadline", _P, _T),
    ("track_deadline", _T, None),
    ("track_deadline", _X, None),
    ("track_deadline", _D, None),
    ("track_deadline", _M, None),
    ("dismiss_deadline", _P, _X),
    ("dismiss_deadline", _T, _X),
    ("dismiss_deadline", _X, None),
    ("dismiss_deadline", _D, None),
    ("dismiss_deadline", _M, None),
    ("complete_deadline", _P, None),
    ("complete_deadline", _T, _D),
    ("complete_deadline", _X, None),
    ("complete_deadline", _D, None),
    # ADR-0018: the user acted after all.
    ("complete_deadline", _M, _D),
]
ALLOWED = [(command, before) for command, before, after in TRANSITIONS if after is not None]
REFUSED = [(command, before) for command, before, after in TRANSITIONS if after is None]
# A status each command accepts.
START = {"track_deadline": _P, "dismiss_deadline": _P, "complete_deadline": _T}


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    deadline_id: UUID,
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        {"deadline_id": str(deadline_id)},
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _about(deadline_id: UUID) -> ObjectRef:
    return ObjectRef(type=ObjectType.DEADLINE, id=deadline_id)


def _deadline_ref(deadline: Deadline) -> ResultRef:
    return ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status=deadline.status.value)


def _finding_ref(finding: Finding) -> ResultRef:
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


async def _reminder_refs(services: CommandServices, user_id: UUID) -> list[ResultRef]:
    """The notifications a command scheduled or cancelled come last in its result (task 4.6)."""
    return [
        ResultRef(type=ObjectType.NOTIFICATION, id=n.id, status=n.status.value)
        for n in await read_notifications(services, user_id)
    ]


def _proposal(command: str, deadline_id: UUID) -> AgentProposalPayload:
    return AgentProposalPayload(
        agent="test_agent", command=command, input={"deadline_id": str(deadline_id)}
    )


def _found(deadline_id: UUID) -> DeadlineFoundPayload:
    return DeadlineFoundPayload(deadline=_about(deadline_id), due_date=date(2026, 10, 23))


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


# --- The user's calls -----------------------------------------------------------------------


def test_the_table_covers_every_status_for_every_command() -> None:
    assert {(command, before) for command, before, _ in TRANSITIONS} == {
        (command, status) for command in COMMANDS for status in DeadlineStatus
    }


@pytest.mark.parametrize(("command", "before", "after"), TRANSITIONS)
async def test_transitions(
    services: CommandServices, command: str, before: DeadlineStatus, after: DeadlineStatus | None
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, before)
    services.clock.value = LATER  # type: ignore[attr-defined]

    if after is None:
        with pytest.raises(TransitionNotAllowedError):
            await _run(services, command, user_id, deadline.id)
        assert await read_deadlines(services, user_id) == [deadline]
        assert await _commands(services, user_id) == ["register_user"]
        return

    result = await _run(services, command, user_id, deadline.id)

    # Only the status and the time change: the date and the rule behind it stay as computed.
    changed = deadline.evolve(status=after, updated_at=LATER)
    assert await read_deadlines(services, user_id) == [changed]
    # Tracking schedules the deadline's reminders; nothing else had any (test_commands_reminders).
    assert result.objects == (_deadline_ref(changed), *await _reminder_refs(services, user_id))


@pytest.mark.parametrize("command", COMMANDS)
async def test_another_users_deadline_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_deadline(services, other_id, START[command])

    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, foreign.id)

    assert await read_deadlines(services, other_id) == [foreign]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", COMMANDS)
async def test_unknown_deadline_is_not_found(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, new_id())


@pytest.mark.parametrize("command", COMMANDS)
async def test_writes_one_user_event(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, START[command])

    result = await _run(services, command, user_id, deadline.id)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", command]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.USER, str(user_id))


@pytest.mark.parametrize("command", COMMANDS)
async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, START[command])
    key = new_id()
    first = await _run(services, command, user_id, deadline.id, key=key)
    deadlines = await read_deadlines(services, user_id)

    again = await _run(services, command, user_id, deadline.id, key=key)

    assert again == first.evolve(replayed=True)
    assert await read_deadlines(services, user_id) == deadlines
    assert await _commands(services, user_id) == ["register_user", command]


@pytest.mark.parametrize("command", COMMANDS)
async def test_a_command_that_started_before_its_rows_were_written_still_applies(
    services: CommandServices, command: str
) -> None:
    # A command takes its time before it waits for the user lock, so the rows it then finds
    # can be newer than the command itself.
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, START[command])
    found = await seed_finding(
        services, user_id, _found(deadline.id), related=[_about(deadline.id)]
    )
    services.clock.value = NOW - timedelta(seconds=1)  # type: ignore[attr-defined]

    await _run(services, command, user_id, deadline.id)

    (stored,) = await read_deadlines(services, user_id)
    (finding,) = await read_findings(services, user_id)
    assert stored.status is not deadline.status
    assert finding.status is not FindingStatus.NEW
    # Timestamps never run backwards.
    assert (stored.updated_at, finding.updated_at) == (deadline.updated_at, found.updated_at)


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize(
    "input", [{}, {"deadline_id": "not-a-uuid"}, {"deadline_id": str(new_id()), "note": "x"}]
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


# --- The inbox ------------------------------------------------------------------------------

_ACCEPTED, _DISMISSED = FindingStatus.ACCEPTED, FindingStatus.DISMISSED


@pytest.mark.parametrize(
    ("command", "found_outcome", "track_outcome", "dismiss_outcome"),
    [
        # A finding that asked for what the user did is accepted, the others are dismissed.
        ("track_deadline", _ACCEPTED, _ACCEPTED, _DISMISSED),
        ("dismiss_deadline", _DISMISSED, _DISMISSED, _ACCEPTED),
        ("complete_deadline", _DISMISSED, _DISMISSED, _DISMISSED),
    ],
)
async def test_the_deadlines_findings_leave_the_inbox(
    services: CommandServices,
    command: str,
    found_outcome: FindingStatus,
    track_outcome: FindingStatus,
    dismiss_outcome: FindingStatus,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, START[command])
    other = await seed_deadline(services, user_id, START[command])
    about = [_about(deadline.id)]
    found = await seed_finding(services, user_id, _found(deadline.id), related=about)
    to_track = await seed_finding(
        services, user_id, _proposal("track_deadline", deadline.id), related=about
    )
    to_dismiss = await seed_finding(
        services, user_id, _proposal("dismiss_deadline", deadline.id), related=about
    )
    # Not about resolving this deadline: another command, another deadline's proposal that
    # only mentions this one, another deadline's findings.
    untouched = [
        await seed_finding(services, user_id, _proposal("note", deadline.id), related=about),
        await seed_finding(services, user_id, _proposal("track_deadline", other.id), related=about),
        await seed_finding(services, user_id, _found(other.id), related=[_about(other.id), *about]),
        await seed_finding(
            services, user_id, _proposal(command, other.id), related=[_about(other.id)]
        ),
    ]
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, command, user_id, deadline.id)

    closed = [
        found.evolve(status=found_outcome, updated_at=LATER),
        to_track.evolve(status=track_outcome, updated_at=LATER),
        to_dismiss.evolve(status=dismiss_outcome, updated_at=LATER),
    ]
    assert await read_findings(services, user_id) == [*closed, *untouched]
    changed, unchanged = await read_deadlines(services, user_id)
    assert unchanged == other
    assert result.objects == (
        _deadline_ref(changed),
        *(_finding_ref(f) for f in closed),
        *await _reminder_refs(services, user_id),
    )


async def test_findings_already_resolved_stay_as_they_are(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    dismissed = await seed_finding(
        services,
        user_id,
        _found(deadline.id),
        related=[_about(deadline.id)],
        status=FindingStatus.DISMISSED,
    )

    result = await _run(services, "track_deadline", user_id, deadline.id)

    assert await read_findings(services, user_id) == [dismissed]
    assert [ref.type for ref in result.objects] == [
        ObjectType.DEADLINE,
        *[ObjectType.NOTIFICATION] * 8,
    ]


# --- Other actors ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", COMMANDS)
async def test_system_actor_is_refused(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, START[command])

    with pytest.raises(ActorNotPermittedError):
        await _run(services, command, user_id, deadline.id, actor=Actor.system("test_job"))

    assert await read_deadlines(services, user_id) == [deadline]


async def test_an_agent_may_not_complete_a_deadline(services: CommandServices) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, DeadlineStatus.TRACKED)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, "complete_deadline", user_id, deadline.id, actor=AGENT)

    assert await read_deadlines(services, user_id) == [deadline]
    assert await read_findings(services, user_id) == []
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize(("command", "before"), [pair for pair in ALLOWED if pair[0] in PROPOSABLE])
async def test_an_agents_call_becomes_a_proposal(
    services: CommandServices, command: str, before: DeadlineStatus
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, before)
    found = await seed_finding(
        services, user_id, _found(deadline.id), related=[_about(deadline.id)]
    )
    services.clock.value = LATER  # type: ignore[attr-defined]

    result = await _run(services, command, user_id, deadline.id, actor=AGENT)

    # Nothing the user sees as decided changes: the deadline and its finding stay as they were.
    assert await read_deadlines(services, user_id) == [deadline]
    unchanged, proposal = await read_findings(services, user_id)
    assert unchanged == found
    assert proposal.kind is FindingKind.AGENT_PROPOSAL
    assert proposal.payload == _proposal(command, deadline.id)
    assert proposal.related_objects == (_about(deadline.id),)
    assert (proposal.status, proposal.origin_event_id) == (FindingStatus.NEW, result.event_id)
    assert result.objects == (_finding_ref(proposal),)
    event = (await read_events(services, user_id))[-1]
    assert (event.command, event.actor_kind, event.actor_id) == (
        command,
        ActorKind.AGENT,
        "test_agent",
    )


@pytest.mark.parametrize(("command", "before"), [pair for pair in REFUSED if pair[0] in PROPOSABLE])
async def test_an_agent_cannot_propose_what_the_user_could_not_do(
    services: CommandServices, command: str, before: DeadlineStatus
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id, before)

    with pytest.raises(TransitionNotAllowedError):
        await _run(services, command, user_id, deadline.id, actor=AGENT)

    assert await read_findings(services, user_id) == []
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("command", PROPOSABLE)
async def test_an_agent_cannot_propose_for_another_users_deadline(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_deadline(services, other_id)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, foreign.id, actor=AGENT)
    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, new_id(), actor=AGENT)

    assert await read_findings(services, user_id) == []
    assert await read_findings(services, other_id) == []


@pytest.mark.parametrize("command", PROPOSABLE)
async def test_replaying_an_agents_call_adds_no_second_proposal(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    key = new_id()
    first = await _run(services, command, user_id, deadline.id, actor=AGENT, key=key)

    again = await _run(services, command, user_id, deadline.id, actor=AGENT, key=key)

    assert again == first.evolve(replayed=True)
    assert len(await read_findings(services, user_id)) == 1
    assert await _commands(services, user_id) == ["register_user", command]
