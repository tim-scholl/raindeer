"""Obligations (ADR-0019): adding one sets its first due date and reminders, the daily job moves
it to the next occurrence, ending it cancels the reminders not yet sent.

NOW is 29.9.2026 13:00 Helsinki. Reminders are at 09:00 Helsinki, stored in UTC: 06:00 before
the clock change on 25.10.2026, 07:00 after it.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_events,
    read_findings,
    read_notifications,
    read_obligations,
    register,
    seed_fact,
    seed_obligation,
    seed_source,
    update_notification,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    ProposalOutdatedError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import NotificationChannel, ObligationKind
from raindeer.domain.models import Notification, Obligation
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import NotificationStatus, ObligationStatus

AGENT = Actor.agent("test_agent")
JOB = Actor.system("daily_jobs")
CHANNELS = (NotificationChannel.IN_APP, NotificationChannel.EMAIL)

MONTHLY_15 = "FREQ=MONTHLY;BYMONTHDAY=15"
FIRST_DUE = date(2026, 10, 15)
REMINDERS_OCTOBER = [
    (14, datetime(2026, 10, 1, 6, 0, tzinfo=UTC)),
    (7, datetime(2026, 10, 8, 6, 0, tzinfo=UTC)),
    (3, datetime(2026, 10, 12, 6, 0, tzinfo=UTC)),
    (1, datetime(2026, 10, 14, 6, 0, tzinfo=UTC)),
]
# The next occurrence, 15.11.2026, is after the clock change.
NEXT_DUE = date(2026, 11, 15)
REMINDERS_NOVEMBER = [
    (14, datetime(2026, 11, 1, 7, 0, tzinfo=UTC)),
    (7, datetime(2026, 11, 8, 7, 0, tzinfo=UTC)),
    (3, datetime(2026, 11, 12, 7, 0, tzinfo=UTC)),
    (1, datetime(2026, 11, 14, 7, 0, tzinfo=UTC)),
]
# 16.10.2026 08:00 Helsinki: the day after the first due date.
DAY_AFTER = datetime(2026, 10, 16, 5, 0, tzinfo=UTC)


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, Any],
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _add_input(
    recurrence: str = MONTHLY_15, first_due: date = FIRST_DUE, **fields: Any
) -> dict[str, Any]:
    return {
        "kind": "income_reporting",
        "recurrence": recurrence,
        "first_due": first_due.isoformat(),
        **fields,
    }


def _set_clock(services: CommandServices, now: datetime) -> None:
    services.clock.value = now  # type: ignore[attr-defined]


def _about(obligation_id: UUID) -> ObjectRef:
    return ObjectRef(type=ObjectType.OBLIGATION, id=obligation_id)


def _obligation_ref(obligation: Obligation) -> ResultRef:
    return ResultRef(type=ObjectType.OBLIGATION, id=obligation.id, status=obligation.status.value)


def _notification_ref(notification: Notification) -> ResultRef:
    return ResultRef(
        type=ObjectType.NOTIFICATION, id=notification.id, status=notification.status.value
    )


def _schedule(notifications: list[Notification]) -> list[tuple[object, ...]]:
    """What the user is reminded of and when, without the ids."""
    return [
        (n.object_ref, n.channel, n.lead_days, n.send_at, n.status)
        for n in sorted(notifications, key=lambda n: (n.send_at, n.channel))
    ]


def _expected(
    obligation_id: UUID,
    reminders: list[tuple[int, datetime]],
    status: NotificationStatus = NotificationStatus.SCHEDULED,
) -> list[tuple[object, ...]]:
    return sorted(
        [
            (_about(obligation_id), channel, lead_days, send_at, status)
            for lead_days, send_at in reminders
            for channel in CHANNELS
        ],
        key=lambda row: (row[3], row[1]),
    )


# --- add_obligation ---------------------------------------------------------------------


async def test_adding_an_obligation_sets_its_next_due_and_reminders(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    result = await _run(services, "add_obligation", user_id, _add_input())

    (obligation,) = await read_obligations(services, user_id)
    assert (
        obligation.kind,
        obligation.recurrence,
        obligation.dtstart,
        obligation.next_due,
        obligation.source,
        obligation.status,
    ) == (
        ObligationKind.INCOME_REPORTING,
        MONTHLY_15,
        FIRST_DUE,
        FIRST_DUE,
        None,
        ObligationStatus.ACTIVE,
    )
    assert obligation.origin_event_id == result.event_id
    notifications = await read_notifications(services, user_id)
    assert _schedule(notifications) == _expected(obligation.id, REMINDERS_OCTOBER)
    assert {n.origin_event_id for n in notifications} == {result.event_id}
    # The obligation first, then the reminders it got.
    assert result.objects[0] == _obligation_ref(obligation)
    assert sorted(result.objects[1:], key=str) == sorted(
        (_notification_ref(n) for n in notifications), key=str
    )


async def test_a_first_due_date_today_is_kept_and_gets_the_reminders_still_ahead(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    # 29.9.2026 is a Tuesday; every reminder before it has passed.
    await _run(
        services, "add_obligation", user_id, _add_input("FREQ=WEEKLY;BYDAY=TU", date(2026, 9, 29))
    )

    (obligation,) = await read_obligations(services, user_id)
    assert obligation.next_due == date(2026, 9, 29)
    assert await read_notifications(services, user_id) == []


@pytest.mark.parametrize("type", [ObjectType.DOCUMENT, ObjectType.DECISION])
async def test_an_obligation_can_name_the_users_document_or_decision(
    services: CommandServices, type: ObjectType
) -> None:
    user_id = await register(services)
    source = await seed_source(services, user_id, type)

    await _run(
        services,
        "add_obligation",
        user_id,
        _add_input(source_object={"type": type.value, "id": str(source.id)}),
    )

    (obligation,) = await read_obligations(services, user_id)
    assert obligation.source == source


async def test_a_source_of_another_type_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    fact = await seed_fact(services, user_id)

    with pytest.raises(InvalidInputError) as raised:
        await _run(
            services,
            "add_obligation",
            user_id,
            _add_input(source_object={"type": "fact", "id": str(fact.id)}),
        )
    assert raised.value.errors == [{"loc": ["source_object", "type"], "type": "literal_error"}]


async def test_a_missing_source_is_not_found(services: CommandServices) -> None:
    user_id = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _run(
            services,
            "add_obligation",
            user_id,
            _add_input(source_object={"type": "decision", "id": str(new_id())}),
        )
    assert await read_obligations(services, user_id) == []


@pytest.mark.parametrize(
    "recurrence",
    [
        "FREQ=DAILY",
        "FREQ=MONTHLY;BYMONTHDAY=15;COUNT=3",
        "FREQ=MONTHLY;BYMONTHDAY=15;UNTIL=20271231",
        "FREQ=WEEKLY;BYDAY=1MO",
        "FREQ=MONTHLY;BYMONTHDAY=31",
        "",
    ],
)
async def test_a_recurrence_outside_the_subset_is_refused(
    services: CommandServices, recurrence: str
) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError) as raised:
        await _run(services, "add_obligation", user_id, _add_input(recurrence))
    # The location and the type only: no part of the rule.
    assert raised.value.errors == [{"loc": ["recurrence"], "type": "value_error"}]
    assert await read_obligations(services, user_id) == []


@pytest.mark.parametrize(
    ("recurrence", "first_due", "error"),
    [
        # Not the 15th: the date typed would not be the obligation's first due date.
        (MONTHLY_15, date(2026, 10, 20), "not_an_occurrence"),
        # 6.10.2026 is a Tuesday.
        ("FREQ=WEEKLY;BYDAY=MO", date(2026, 10, 6), "not_an_occurrence"),
        # dateutil would skip the months without a 30th (task 4.4).
        ("FREQ=MONTHLY", date(2026, 10, 30), "value_error"),
        # Yesterday in Helsinki.
        (MONTHLY_15, date(2026, 9, 15), "in_the_past"),
        ("FREQ=WEEKLY;BYDAY=MO", date(2026, 9, 28), "in_the_past"),
    ],
)
async def test_a_first_due_date_the_obligation_cant_start_on_is_refused(
    services: CommandServices, recurrence: str, first_due: date, error: str
) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError) as raised:
        await _run(services, "add_obligation", user_id, _add_input(recurrence, first_due))
    assert raised.value.errors == [{"loc": ["first_due"], "type": error}]
    assert await read_obligations(services, user_id) == []


async def test_a_monthly_rule_repeats_the_first_due_dates_day(services: CommandServices) -> None:
    user_id = await register(services)

    await _run(services, "add_obligation", user_id, _add_input("FREQ=MONTHLY", date(2026, 10, 28)))

    (obligation,) = await read_obligations(services, user_id)
    assert obligation.next_due == date(2026, 10, 28)


async def test_an_agents_obligation_is_only_a_proposal_until_accepted(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    await _run(services, "add_obligation", user_id, _add_input(), actor=AGENT)

    assert await read_obligations(services, user_id) == []
    assert await read_notifications(services, user_id) == []
    (proposal,) = await read_findings(services, user_id)
    assert proposal.kind is FindingKind.AGENT_PROPOSAL
    assert isinstance(proposal.payload, AgentProposalPayload)
    assert proposal.payload.command == "add_obligation"
    # The validated input, as the user's call will get it.
    assert proposal.payload.input == _add_input(source_object=None)

    await _run(services, "accept_finding", user_id, {"finding_id": str(proposal.id)})

    (obligation,) = await read_obligations(services, user_id)
    assert (obligation.next_due, obligation.status) == (FIRST_DUE, ObligationStatus.ACTIVE)
    # The agent's call and the user's: only the user's created the obligation.
    _, added = [e for e in await read_events(services, user_id) if e.command == "add_obligation"]
    assert (added.actor_kind, added.actor_id) == (ActorKind.USER, str(user_id))
    assert obligation.origin_event_id == added.id
    notifications = await read_notifications(services, user_id)
    assert _schedule(notifications) == _expected(obligation.id, REMINDERS_OCTOBER)


async def test_an_agents_obligation_whose_date_has_passed_cant_be_accepted(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _run(services, "add_obligation", user_id, _add_input(), actor=AGENT)
    (proposal,) = await read_findings(services, user_id)
    _set_clock(services, DAY_AFTER)

    # Checked against today when the user accepts it (owner, task 4.7 planning); the proposal
    # no longer fits (task 7.7).
    with pytest.raises(ProposalOutdatedError) as raised:
        await _run(services, "accept_finding", user_id, {"finding_id": str(proposal.id)})
    refused = raised.value.__cause__
    assert isinstance(refused, InvalidInputError)
    assert refused.errors == [{"loc": ["first_due"], "type": "in_the_past"}]
    assert await read_obligations(services, user_id) == []
    assert await read_findings(services, user_id) == [proposal]


async def test_an_agents_obligation_outside_the_subset_is_not_proposed(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError):
        await _run(services, "add_obligation", user_id, _add_input("FREQ=DAILY"), actor=AGENT)
    assert await read_findings(services, user_id) == []


# --- advance_obligations ------------------------------------------------------------------


async def test_advancing_after_the_due_date_moves_one_occurrence_on(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _run(services, "add_obligation", user_id, _add_input())
    (added,) = await read_obligations(services, user_id)
    _set_clock(services, DAY_AFTER)

    result = await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    (obligation,) = await read_obligations(services, user_id)
    assert (obligation.dtstart, obligation.next_due) == (FIRST_DUE, NEXT_DUE)
    assert obligation.updated_at == DAY_AFTER
    notifications = await read_notifications(services, user_id)
    # October's reminders the worker didn't send are cancelled: that date has gone.
    # November's are new, from the job's event.
    assert _schedule(notifications) == _expected(
        added.id, REMINDERS_OCTOBER, NotificationStatus.CANCELLED
    ) + _expected(added.id, REMINDERS_NOVEMBER)
    november = [n for n in notifications if n.send_at.month == 11]
    assert {n.origin_event_id for n in november} == {result.event_id}
    assert result.objects[0] == _obligation_ref(obligation)
    assert sorted(result.objects[1:], key=str) == sorted(
        (_notification_ref(n) for n in notifications), key=str
    )


async def test_advancing_leaves_the_reminders_already_sent(services: CommandServices) -> None:
    user_id = await register(services)
    await _run(services, "add_obligation", user_id, _add_input())
    for notification in await read_notifications(services, user_id):
        sent = notification.evolve(status=NotificationStatus.SENT, sent_at=notification.send_at)
        await update_notification(services, sent)
    _set_clock(services, DAY_AFTER)

    result = await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    statuses = [n.status for n in await read_notifications(services, user_id)]
    assert sorted(statuses) == [NotificationStatus.SCHEDULED] * 8 + [NotificationStatus.SENT] * 8
    # The obligation and November's eight: nothing cancelled.
    assert len(result.objects) == 9


async def test_advancing_on_an_occurrence_keeps_that_day(services: CommandServices) -> None:
    user_id = await register(services)
    # Every Monday from 5.10.2026; the job runs on Monday 12.10.2026 at 08:00 Helsinki.
    await seed_obligation(
        services,
        user_id,
        recurrence="FREQ=WEEKLY;BYDAY=MO",
        dtstart=date(2026, 10, 5),
        next_due=date(2026, 10, 5),
    )
    _set_clock(services, datetime(2026, 10, 12, 5, 0, tzinfo=UTC))

    await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    (advanced,) = await read_obligations(services, user_id)
    assert advanced.next_due == date(2026, 10, 12)
    # Due today: every lead time has passed.
    assert await read_notifications(services, user_id) == []


async def test_today_is_the_helsinki_date(services: CommandServices) -> None:
    user_id = await register(services)
    await seed_obligation(services, user_id)
    # 16.10.2026 00:30 Helsinki, still 15.10 in UTC.
    _set_clock(services, datetime(2026, 10, 15, 21, 30, tzinfo=UTC))

    await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    (advanced,) = await read_obligations(services, user_id)
    assert advanced.next_due == NEXT_DUE

    # 30.9.2026 01:00 Helsinki, still 29.9 in UTC: 29.9 has passed.
    _set_clock(services, datetime(2026, 9, 29, 22, 0, tzinfo=UTC))
    with pytest.raises(InvalidInputError) as raised:
        await _run(
            services,
            "add_obligation",
            user_id,
            _add_input("FREQ=WEEKLY;BYDAY=TU", date(2026, 9, 29)),
        )
    assert raised.value.errors == [{"loc": ["first_due"], "type": "in_the_past"}]


async def test_advancing_again_the_same_day_changes_nothing(services: CommandServices) -> None:
    user_id = await register(services)
    await _run(services, "add_obligation", user_id, _add_input())
    _set_clock(services, DAY_AFTER)
    await _run(services, "advance_obligations", user_id, {}, actor=JOB)
    before = (
        await read_obligations(services, user_id),
        await read_notifications(services, user_id),
    )

    result = await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    assert result.objects == ()
    after = (await read_obligations(services, user_id), await read_notifications(services, user_id))
    assert after == before


async def test_an_obligation_due_today_is_not_advanced(services: CommandServices) -> None:
    user_id = await register(services)
    obligation = await seed_obligation(services, user_id)
    # 15.10.2026 23:30 Helsinki.
    _set_clock(services, datetime(2026, 10, 15, 20, 30, tzinfo=UTC))

    result = await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    assert result.objects == ()
    assert await read_obligations(services, user_id) == [obligation]


async def test_advancing_after_missed_runs_goes_to_the_first_occurrence_from_today(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    # Every Monday from 5.10.2026; the job didn't run until Wednesday 21.10.2026.
    obligation = await seed_obligation(
        services,
        user_id,
        recurrence="FREQ=WEEKLY;BYDAY=MO",
        dtstart=date(2026, 10, 5),
        next_due=date(2026, 10, 5),
    )
    _set_clock(services, datetime(2026, 10, 21, 5, 0, tzinfo=UTC))

    await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    (advanced,) = await read_obligations(services, user_id)
    assert advanced.next_due == date(2026, 10, 26)
    # 3 and 1 days before 26.10.2026; the 1-day one is on the clock change day.
    assert _schedule(await read_notifications(services, user_id)) == _expected(
        obligation.id,
        [
            (3, datetime(2026, 10, 23, 6, 0, tzinfo=UTC)),
            (1, datetime(2026, 10, 25, 7, 0, tzinfo=UTC)),
        ],
    )


async def test_only_the_users_active_obligations_are_advanced(services: CommandServices) -> None:
    user_id = await register(services)
    other = await register(services)
    ended = await seed_obligation(services, user_id, ObligationStatus.ENDED)
    others = await seed_obligation(services, other)
    _set_clock(services, DAY_AFTER)

    result = await _run(services, "advance_obligations", user_id, {}, actor=JOB)

    assert result.objects == ()
    assert await read_obligations(services, user_id) == [ended]
    assert await read_obligations(services, other) == [others]
    assert await read_notifications(services, user_id) == []


async def test_only_a_system_job_advances_obligations(services: CommandServices) -> None:
    user_id = await register(services)

    for actor in (Actor.user(user_id), AGENT):
        with pytest.raises(ActorNotPermittedError):
            await _run(services, "advance_obligations", user_id, {}, actor=actor)


# --- end_obligation -----------------------------------------------------------------------


async def test_ending_cancels_the_reminders_not_yet_sent(services: CommandServices) -> None:
    user_id = await register(services)
    await _run(services, "add_obligation", user_id, _add_input())
    (obligation,) = await read_obligations(services, user_id)
    notifications = await read_notifications(services, user_id)
    first = min(notifications, key=lambda n: (n.send_at, n.channel))
    sent_at = first.send_at
    await update_notification(
        services, first.evolve(status=NotificationStatus.SENT, sent_at=sent_at)
    )
    _set_clock(services, datetime(2026, 10, 2, 6, 0, tzinfo=UTC))

    result = await _run(services, "end_obligation", user_id, {"obligation_id": str(obligation.id)})

    (ended,) = await read_obligations(services, user_id)
    assert ended.status is ObligationStatus.ENDED
    after = await read_notifications(services, user_id)
    statuses = sorted((n.status for n in after), key=str)
    assert statuses == [NotificationStatus.CANCELLED] * 7 + [NotificationStatus.SENT]
    cancelled = [n for n in after if n.status is NotificationStatus.CANCELLED]
    assert result.objects[0] == _obligation_ref(ended)
    assert sorted(result.objects[1:], key=str) == sorted(
        (_notification_ref(n) for n in cancelled), key=str
    )


async def test_an_ended_obligation_cant_end_again(services: CommandServices) -> None:
    user_id = await register(services)
    obligation = await seed_obligation(services, user_id, ObligationStatus.ENDED)

    with pytest.raises(TransitionNotAllowedError):
        await _run(services, "end_obligation", user_id, {"obligation_id": str(obligation.id)})


async def test_a_missing_obligation_is_not_found(services: CommandServices) -> None:
    user_id = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, "end_obligation", user_id, {"obligation_id": str(new_id())})
