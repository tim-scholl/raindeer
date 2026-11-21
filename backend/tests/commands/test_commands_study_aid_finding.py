"""recompute_benefits settles the study aid's `income_limit_at_risk` finding and proposes the
return deadline it points to (ADR-0034, 4 and 5; phase 12, D12). Values are TEST values: twelve
aid months of 100,00 EUR in 2026 (limit 13 416, tolerance 374), earned income 1 500,00 a month."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    read_deadlines,
    read_events,
    read_findings,
    register,
    seed_fact,
)

from corpus_support import seed_rule_parameters
from raindeer.commands._benefits import RECOMPUTE_JOB
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    FindingKind,
    IncomeLimitAtRiskPayload,
    Severity,
    StudyAidGiveUpAction,
    StudyAidGiveUpMonth,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineKind
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, FactStatus, FindingStatus
from raindeer.domain.values import CodeValue, Money, MoneyValue
from raindeer.engines.deadlines.rules import TABLE_VERSION
from raindeer.engines.rules import study_aid
from raindeer.intake.facts import month_bounds
from raindeer.worker.tasks import run_recompute_benefits

AT_RISK = FindingKind.INCOME_LIMIT_AT_RISK
EARNED = "income.earned_monthly_gross"
# The command tests' fixed clock is 2026-09-29: October to December are planned months.
STUDENT = CodeValue(value="student")


def _cents(euros: int) -> Money:
    return Money(cents=euros * 100)


@pytest.fixture(autouse=True)
async def _parameters(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)


async def _situation(services: CommandServices, user_id: UUID, value: CodeValue = STUDENT) -> None:
    await seed_fact(services, user_id, FactStatus.CONFIRMED, key="situation.main", value=value)


async def _months(
    services: CommandServices,
    user_id: UUID,
    key: str,
    year: int,
    months: range,
    euros: int,
) -> None:
    for month in months:
        first, last = month_bounds(date(year, month, 1))
        await seed_fact(
            services,
            user_id,
            FactStatus.CONFIRMED,
            key=key,
            value=MoneyValue(value=_cents(euros)),
            valid_from=first,
            valid_to=last,
        )


async def _student_at_risk(services: CommandServices) -> UUID:
    """A student with aid in every month of 2026 and 1 500 EUR earned in January to August: the
    projection (September onward estimated at August's pay) is 18 000, excess 4 584."""
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 1500)
    return user_id


async def _recompute(services: CommandServices, user_id: UUID) -> None:
    await run_recompute_benefits(services, user_id)


def _at(services: CommandServices, moment: datetime) -> None:
    services.clock.value = moment  # type: ignore[attr-defined]


async def _user(services: CommandServices, user_id: UUID, name: str, input: dict[str, Any]) -> None:
    await dispatch(
        services, name, input, actor=Actor.user(user_id), user_id=user_id, idempotency_key=new_id()
    )


async def _at_risk(services: CommandServices, user_id: UUID) -> list[Finding]:
    return [f for f in await read_findings(services, user_id) if f.kind is AT_RISK]


def _payload(finding: Finding) -> IncomeLimitAtRiskPayload:
    assert isinstance(finding.payload, IncomeLimitAtRiskPayload)
    return finding.payload


def _expected(deadline: ObjectRef, **changes: Any) -> IncomeLimitAtRiskPayload:
    """12 aid months of 100,00: 12 x 1 118 = 13 416; 18 000 - 13 416 = 4 584 > 374; ceil(4 584 /
    2 237) = 3 months recovered (December, November, October): 300,00 + 7,5 % = 22,50 -> 322,50;
    give up ceil((4 584 - 374) / 2 237) = 2 of the smallest: the planned December and November."""
    fields: dict[str, Any] = {
        "year": 2026,
        "counted_total": _cents(18_000),
        "limit": _cents(13_416),
        "excess": _cents(4_584),
        "recovered_months": (date(2026, 12, 1), date(2026, 11, 1), date(2026, 10, 1)),
        "recovery_total": Money(cents=32_250),
        "give_up": (
            StudyAidGiveUpMonth(
                month=date(2026, 12, 1), aid=_cents(100), action=StudyAidGiveUpAction.CANCEL
            ),
            StudyAidGiveUpMonth(
                month=date(2026, 11, 1), aid=_cents(100), action=StudyAidGiveUpAction.CANCEL
            ),
        ),
        "return_by": date(2027, 4, 30),
        "deadline": deadline,
        "rules_version": study_aid.VERSION,
        "provenance": ProvenanceKind.ESTIMATED,
    }
    return IncomeLimitAtRiskPayload.model_validate({**fields, **changes})


async def test_a_student_over_the_limit_gets_one_finding_and_a_proposed_return_deadline(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)

    await _recompute(services, user_id)

    (deadline,) = await read_deadlines(services, user_id)
    assert (deadline.kind, deadline.status) == (DeadlineKind.OTHER, DeadlineStatus.PROPOSED)
    assert deadline.due_date == date(2027, 4, 30)
    assert deadline.rule_id == "study_aid.voluntary_return"
    assert deadline.rule_inputs["table_version"] == TABLE_VERSION == "2026-11-21"
    assert deadline.rule_inputs["aid_year"] == 2026
    assert deadline.source_decision_id is None
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    (finding,) = await _at_risk(services, user_id)
    assert _payload(finding) == _expected(about)
    assert finding.related_objects == (about,)
    assert (finding.status, finding.severity) == (FindingStatus.NEW, Severity.ATTENTION)
    assert (finding.title, finding.body) == (None, None)
    (event,) = [
        e for e in await read_events(services, user_id) if e.command == "recompute_benefits"
    ]
    assert event.actor_id == RECOMPUTE_JOB


async def test_a_second_run_adds_nothing(services: CommandServices) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    findings, deadlines = (
        await read_findings(services, user_id),
        await read_deadlines(services, user_id),
    )
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    assert await read_findings(services, user_id) == findings
    assert await read_deadlines(services, user_id) == deadlines
    first, second = [e for e in await read_events(services, user_id) if e.actor_id == RECOMPUTE_JOB]
    assert first.result and second.result == ()


async def test_tracking_the_deadline_answers_the_finding_and_it_isnt_raised_again(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (deadline,) = await read_deadlines(services, user_id)

    await _user(services, user_id, "track_deadline", {"deadline_id": str(deadline.id)})

    (tracked,) = await read_deadlines(services, user_id)
    assert tracked.status is DeadlineStatus.TRACKED
    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.ACCEPTED
    await _recompute(services, user_id)
    assert len(await _at_risk(services, user_id)) == 1
    assert [d.id for d in await read_deadlines(services, user_id)] == [deadline.id]


async def test_dismissing_the_deadline_dismisses_the_finding_for_good(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (deadline,) = await read_deadlines(services, user_id)

    await _user(services, user_id, "dismiss_deadline", {"deadline_id": str(deadline.id)})

    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.DISMISSED
    await _recompute(services, user_id)
    assert len(await _at_risk(services, user_id)) == 1
    assert len(await read_deadlines(services, user_id)) == 1


async def test_the_open_finding_follows_the_numbers_and_keeps_its_deadline(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (deadline,) = await read_deadlines(services, user_id)
    # September's pay is 3 000: October to December are estimated at it.
    await _months(services, user_id, EARNED, 2026, range(9, 10), 3000)
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.NEW
    payload = _payload(finding)
    assert payload.deadline == ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    # Sep 3 000, then Oct-Dec estimated at September's pay: 8 x 1 500 + 4 x 3 000 = 24 000.
    assert (payload.counted_total, payload.excess) == (_cents(24_000), _cents(10_584))
    assert len(payload.recovered_months) == 5
    assert [d.id for d in await read_deadlines(services, user_id)] == [deadline.id]


async def test_the_finding_and_its_proposed_deadline_are_withdrawn_when_the_excess_falls(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    # September's pay is 400, and the rest of the year is estimated at it: 12 000 + 4 x 400 =
    # 13 600, excess 184 <= 374.
    await _months(services, user_id, EARNED, 2026, range(9, 10), 400)
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.DISMISSED
    (deadline,) = await read_deadlines(services, user_id)
    assert deadline.status is DeadlineStatus.DISMISSED


async def test_a_tracked_deadline_stays_when_the_excess_falls(services: CommandServices) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (deadline,) = await read_deadlines(services, user_id)
    await _user(services, user_id, "track_deadline", {"deadline_id": str(deadline.id)})
    await _months(services, user_id, EARNED, 2026, range(9, 10), 400)
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    (kept,) = await read_deadlines(services, user_id)
    assert kept.status is DeadlineStatus.TRACKED


async def test_a_non_student_gets_no_finding_and_no_deadline(services: CommandServices) -> None:
    user_id = await _student_at_risk(services)
    await _situation(services, user_id, CodeValue(value="full_time_work"))

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []
    assert await read_deadlines(services, user_id) == []


async def test_a_user_without_a_situation_gets_none(services: CommandServices) -> None:
    user_id = await register(services)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 1500)

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []
    assert await read_deadlines(services, user_id) == []


async def test_a_student_without_aid_months_gets_none(services: CommandServices) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 5000)

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []
    assert await read_deadlines(services, user_id) == []


async def test_a_student_within_the_limit_gets_none(services: CommandServices) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 1000)

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []
    assert await read_deadlines(services, user_id) == []


async def test_last_years_finding_stays_until_its_return_date(services: CommandServices) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 13), 1500)
    _at(services, datetime(2026, 12, 20, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (finding,) = await _at_risk(services, user_id)
    assert _payload(finding).year == 2026

    # February 2027: 2026's aid can still be returned (by 30 April 2027).
    _at(services, datetime(2027, 2, 10, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (still,) = await _at_risk(services, user_id)
    assert (still.id, still.status) == (finding.id, FindingStatus.NEW)

    # After the return date the year is no longer looked at: the finding is withdrawn.
    _at(services, datetime(2027, 5, 3, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (gone,) = await _at_risk(services, user_id)
    assert gone.status is FindingStatus.DISMISSED
    (deadline,) = await read_deadlines(services, user_id)
    assert deadline.status is DeadlineStatus.DISMISSED


async def test_the_finding_carries_the_engines_provenance(services: CommandServices) -> None:
    user_id = await _student_at_risk(services)

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    # September to December are estimated at August's pay.
    assert _payload(finding).provenance is ProvenanceKind.ESTIMATED


async def test_a_year_withdrawn_by_the_system_is_raised_again_when_the_excess_rises(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (first_deadline,) = await read_deadlines(services, user_id)
    # September's pay is 400: 12 000 + 4 x 400 = 13 600, excess 184 <= 374, so it is withdrawn.
    await _months(services, user_id, EARNED, 2026, range(9, 10), 400)
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (withdrawn,) = await _at_risk(services, user_id)
    assert withdrawn.status is FindingStatus.DISMISSED

    # October's pay is 3 000: 12 400 + 3 x 3 000 = 21 400, above the limit and the tolerance again.
    await _months(services, user_id, EARNED, 2026, range(10, 11), 3000)
    _at(services, datetime(2026, 10, 15, 9, tzinfo=UTC))
    await _recompute(services, user_id)

    findings = await _at_risk(services, user_id)
    (again,) = [f for f in findings if f.status is FindingStatus.NEW]
    assert len(findings) == 2
    deadlines = {d.id: d for d in await read_deadlines(services, user_id)}
    assert deadlines[first_deadline.id].status is DeadlineStatus.DISMISSED
    assert _payload(again).deadline.id != first_deadline.id
    assert deadlines[_payload(again).deadline.id].status is DeadlineStatus.PROPOSED


async def test_a_year_the_user_dismissed_stays_answered_when_the_excess_dips_and_rises(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)
    (deadline,) = await read_deadlines(services, user_id)
    await _user(services, user_id, "dismiss_deadline", {"deadline_id": str(deadline.id)})
    await _months(services, user_id, EARNED, 2026, range(9, 10), 400)
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    await _months(services, user_id, EARNED, 2026, range(10, 11), 3000)
    _at(services, datetime(2026, 10, 15, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.DISMISSED
    assert len(await read_deadlines(services, user_id)) == 1


async def _september_pay(services: CommandServices, user_id: UUID, cents: int) -> None:
    first, last = month_bounds(date(2026, 9, 1))
    await seed_fact(
        services,
        user_id,
        FactStatus.CONFIRMED,
        key=EARNED,
        value=MoneyValue(value=Money(cents=cents)),
        valid_from=first,
        valid_to=last,
    )
    _at(services, datetime(2026, 9, 30, 9, tzinfo=UTC))


# Jan-Aug 12 000, September's pay P and October to December estimated at it: 12 000 + 4 P; the
# limit is 13 416 and the tolerance 374, so the excess is 374,00 at P = 447,50.
async def test_an_excess_of_exactly_the_tolerance_withdraws_the_finding(
    services: CommandServices,
) -> None:
    user_id = await _student_at_risk(services)
    await _recompute(services, user_id)

    await _september_pay(services, user_id, 44_750)
    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert finding.status is FindingStatus.DISMISSED


async def test_an_excess_of_exactly_the_tolerance_raises_no_finding(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 1500)
    await _september_pay(services, user_id, 44_750)

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []


async def test_an_excess_a_cent_over_the_tolerance_raises_the_finding(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 9), 1500)
    await _september_pay(services, user_id, 44_751)

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert _payload(finding).excess == Money(cents=37_404)


async def test_a_former_student_keeps_last_years_finding_until_its_return_date(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 13), 1500)
    _at(services, datetime(2026, 12, 20, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (finding,) = await _at_risk(services, user_id)

    # Graduated: from January 2027 the situation is work, but 2026's aid is still to be returned.
    first, _ = month_bounds(date(2027, 1, 1))
    await seed_fact(
        services,
        user_id,
        FactStatus.CONFIRMED,
        key="situation.main",
        value=CodeValue(value="full_time_work"),
        valid_from=first,
    )
    _at(services, datetime(2027, 2, 10, 9, tzinfo=UTC))
    await _recompute(services, user_id)

    (still,) = await _at_risk(services, user_id)
    assert (still.id, still.status) == (finding.id, FindingStatus.NEW)


async def test_a_former_student_gets_last_years_finding_and_deadline(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 13), 1500)
    await _situation(services, user_id, CodeValue(value="full_time_work"))
    _at(services, datetime(2027, 2, 10, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    (finding,) = await _at_risk(services, user_id)
    assert _payload(finding).year == 2026
    (deadline,) = await read_deadlines(services, user_id)
    assert (deadline.due_date, deadline.status) == (date(2027, 4, 30), DeadlineStatus.PROPOSED)


async def test_this_years_finding_still_needs_a_student(services: CommandServices) -> None:
    user_id = await register(services)
    await _situation(services, user_id, CodeValue(value="full_time_work"))
    await _months(services, user_id, study_aid.AID, 2027, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2027, range(1, 13), 3000)
    _at(services, datetime(2027, 2, 10, 9, tzinfo=UTC))

    await _recompute(services, user_id)

    assert await _at_risk(services, user_id) == []


async def test_last_years_finding_stays_through_30_april_and_goes_on_1_may(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    await _situation(services, user_id)
    await _months(services, user_id, study_aid.AID, 2026, range(1, 13), 100)
    await _months(services, user_id, EARNED, 2026, range(1, 13), 1500)
    _at(services, datetime(2026, 12, 20, 9, tzinfo=UTC))
    await _recompute(services, user_id)

    _at(services, datetime(2027, 4, 30, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (on_the_day,) = await _at_risk(services, user_id)
    assert on_the_day.status is FindingStatus.NEW

    _at(services, datetime(2027, 5, 1, 9, tzinfo=UTC))
    await _recompute(services, user_id)
    (next_day,) = await _at_risk(services, user_id)
    assert next_day.status is FindingStatus.DISMISSED
