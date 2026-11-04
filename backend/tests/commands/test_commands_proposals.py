"""An agent proposing what an open proposal already proposes gets that finding back (ADR-0008
amendment 2026-11-03, task 7.7): the same deadline step, the same fact key and value, the same
command with the same input. The generic path is in test_commands_dispatch.py."""

from typing import Any
from uuid import UUID

import pytest
from command_support import read_events, read_facts, read_findings, register, seed_deadline

from raindeer.commands._framework import Actor, CommandResult, CommandServices, dispatch
from raindeer.domain.findings import AgentProposalPayload
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import FactStatus, FindingStatus

AGENT = Actor.agent("test_agent")
RENT = "housing.rent_monthly"
OBLIGATION = {
    "kind": "income_reporting",
    "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
    "first_due": "2026-10-15",
}


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, Any],
    actor: Actor = AGENT,
) -> CommandResult:
    return await dispatch(
        services, command, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )


def _answers(*answers: tuple[str, int]) -> dict[str, Any]:
    return {
        "answers": [
            {"key": key, "value": {"type": "money", "value": {"cents": cents}}}
            for key, cents in answers
        ]
    }


async def _open_proposals(services: CommandServices, user_id: UUID) -> list[AgentProposalPayload]:
    payloads = []
    for finding in await read_findings(services, user_id):
        if finding.status is FindingStatus.NEW:
            assert isinstance(finding.payload, AgentProposalPayload)
            payloads.append(finding.payload)
    return payloads


# --- Deadlines ------------------------------------------------------------------------------


async def test_another_users_open_proposal_is_not_returned(services: CommandServices) -> None:
    user_id = await register(services)
    other_id = await register(services)
    theirs = await _run(services, "add_obligation", other_id, OBLIGATION)

    mine = await _run(services, "add_obligation", user_id, OBLIGATION)

    assert mine.objects != theirs.objects
    assert len(await _open_proposals(services, user_id)) == 1
    assert len(await _open_proposals(services, other_id)) == 1


@pytest.mark.parametrize("command", ["track_deadline", "dismiss_deadline"])
async def test_the_same_deadline_step_is_proposed_once(
    services: CommandServices, command: str
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    input = {"deadline_id": str(deadline.id)}

    first = await _run(services, command, user_id, input)
    second = await _run(services, command, user_id, input, Actor.agent("other_agent"))

    assert first.objects == second.objects
    assert len(await read_findings(services, user_id)) == 1
    assert [e.command for e in await read_events(services, user_id)] == [
        "register_user",
        command,
        command,
    ]


async def test_another_step_for_the_same_deadline_is_another_proposal(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    deadline = await seed_deadline(services, user_id)
    input = {"deadline_id": str(deadline.id)}

    await _run(services, "track_deadline", user_id, input)
    await _run(services, "dismiss_deadline", user_id, input)

    commands = sorted(p.command for p in await _open_proposals(services, user_id))
    assert commands == ["dismiss_deadline", "track_deadline"]


async def test_another_deadline_is_another_proposal(services: CommandServices) -> None:
    user_id = await register(services)
    for _ in range(2):
        deadline = await seed_deadline(services, user_id)
        await _run(services, "track_deadline", user_id, {"deadline_id": str(deadline.id)})
    assert len(await _open_proposals(services, user_id)) == 2


# --- The generic path ----------------------------------------------------------------------


async def test_the_same_obligation_is_proposed_once(services: CommandServices) -> None:
    user_id = await register(services)
    first = await _run(services, "add_obligation", user_id, OBLIGATION)
    second = await _run(services, "add_obligation", user_id, OBLIGATION)
    other = await _run(
        services, "add_obligation", user_id, {**OBLIGATION, "first_due": "2026-11-15"}
    )

    assert first.objects == second.objects != other.objects
    assert len(await _open_proposals(services, user_id)) == 2


async def test_an_accepted_proposal_is_proposed_anew(services: CommandServices) -> None:
    user_id = await register(services)
    first = await _run(services, "add_obligation", user_id, OBLIGATION)
    (ref,) = first.objects
    await _run(
        services, "accept_finding", user_id, {"finding_id": str(ref.id)}, Actor.user(user_id)
    )

    # Only the inbox counts: once accepted, the same proposal is a new one.
    second = await _run(services, "add_obligation", user_id, OBLIGATION)

    assert second.objects[0].id != ref.id
    assert len(await _open_proposals(services, user_id)) == 1


# --- Onboarding answers ----------------------------------------------------------------------


async def test_the_same_answer_is_proposed_once(services: CommandServices) -> None:
    user_id = await register(services)
    first = await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))
    second = await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))

    # The proposed fact and its finding, both from the first call.
    assert first.objects == second.objects
    (fact,) = await read_facts(services, user_id)
    assert fact.status is FactStatus.PROPOSED
    (proposal,) = await _open_proposals(services, user_id)
    assert proposal.input == {"fact_id": str(fact.id)}


async def test_another_value_for_the_key_is_another_proposal(services: CommandServices) -> None:
    user_id = await register(services)
    await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))
    await _run(services, "answer_onboarding", user_id, _answers((RENT, 62_000)))

    assert len(await read_facts(services, user_id)) == 2
    assert len(await _open_proposals(services, user_id)) == 2


async def test_only_the_repeated_answer_of_a_call_is_deduped(services: CommandServices) -> None:
    user_id = await register(services)
    first = await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))

    second = await _run(
        services,
        "answer_onboarding",
        user_id,
        _answers(("housing.utilities_monthly", 4_000), (RENT, 61_000)),
    )

    # In the order of the answers: the new fact and its finding, then the open ones.
    assert second.objects[2:] == first.objects
    assert second.objects[0].id not in {ref.id for ref in first.objects}
    assert len(await read_facts(services, user_id)) == 2
    assert len(await _open_proposals(services, user_id)) == 2


@pytest.mark.parametrize("resolve", ["dismiss_finding", "confirm_fact"])
async def test_a_resolved_answer_is_proposed_anew(services: CommandServices, resolve: str) -> None:
    user_id = await register(services)
    first = await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))
    fact_ref, finding_ref = first.objects
    input = (
        {"finding_id": str(finding_ref.id)}
        if resolve == "dismiss_finding"
        else {"fact_id": str(fact_ref.id)}
    )
    await _run(services, resolve, user_id, input, Actor.user(user_id))

    second = await _run(services, "answer_onboarding", user_id, _answers((RENT, 61_000)))

    assert {ref.id for ref in second.objects}.isdisjoint({ref.id for ref in first.objects})
    assert len(await _open_proposals(services, user_id)) == 1
