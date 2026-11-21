"""What the deadline commands share: proposing deadlines, the status change, the agent's
proposal, the inbox and the reminders.

A deadline's date and rule come from the deadline engine (or its rules table) and are never
changed here; these commands only propose it or move its status. When the user resolves a
deadline, the findings that asked for that leave the inbox (ADR-0008).
"""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

import structlog

from raindeer.commands import _reminders as reminders
from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._findings import add_system_finding, finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, record_proposal
from raindeer.db.repositories import DeadlineRepository, FindingRepository, NotFoundError
from raindeer.domain.findings import (
    AgentProposalPayload,
    DeadlineFoundPayload,
    IncomeLimitAtRiskPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.lifecycles import DEADLINE_LIFECYCLE
from raindeer.domain.models import Deadline, Decision, Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DeadlineStatus, FindingStatus
from raindeer.engines.deadlines.appeal import (
    AppealDeadline,
    NoDeadline,
    NoDeadlineReason,
    appeal_deadline,
)
from raindeer.engines.deadlines.rules import STUDY_AID_RETURN, TABLE_VERSION, fixed_due_date

logger = structlog.get_logger(__name__)

TRACK_DEADLINE = "track_deadline"
DISMISS_DEADLINE = "dismiss_deadline"
COMPLETE_DEADLINE = "complete_deadline"
# The deadline commands an agent's proposal can name as its follow-up.
_PROPOSABLE = frozenset({TRACK_DEADLINE, DISMISS_DEADLINE})


def deadline_ref(deadline: Deadline) -> ResultRef:
    return ResultRef(type=ObjectType.DEADLINE, id=deadline.id, status=deadline.status.value)


async def propose_for_decisions(
    ctx: CommandContext, decisions: Sequence[Decision]
) -> list[ResultRef]:
    """Propose the appeal deadline of each letter among the confirmed `decisions`, with a
    `deadline_found` card (ADR-0018).

    The rows of one letter share one deadline: each row's date is computed and the earliest wins
    (on a tie, the row in force last is its source); when any row's date has passed, the letter
    gets none. The card is about the deadline and every row. A row the engine gives no deadline
    is logged by its reason code only.
    """
    rows_by_letter: dict[UUID, list[Decision]] = {}
    for decision in decisions:
        rows_by_letter.setdefault(decision.document_id, []).append(decision)
    refs: list[ResultRef] = []
    for rows in rows_by_letter.values():
        found = _earliest(rows, ctx.today)
        if found is not None:
            refs += await _propose(ctx, *found, rows)
    return refs


def _earliest(rows: list[Decision], today: date) -> tuple[Decision, AppealDeadline] | None:
    found: list[tuple[Decision, AppealDeadline]] = []
    past_due = False
    # The row in force last first, so `min` keeps it on a tie.
    for row in sorted(rows, key=_start, reverse=True):
        result = appeal_deadline(row, today)
        if isinstance(result, NoDeadline):
            logger.info("deadline_not_proposed", reason=result.reason.value)
            past_due = past_due or result.reason is NoDeadlineReason.PAST_DUE
        else:
            found.append((row, result))
    if past_due:
        # The letter's earliest date has passed: another row's later date would be late.
        return None
    return min(found, key=lambda pair: pair[1].due_date, default=None)


def _start(decision: Decision) -> tuple[date, UUID]:
    return (decision.period.start if decision.period else date.min, decision.id)


async def _propose(
    ctx: CommandContext, source: Decision, result: AppealDeadline, rows: list[Decision]
) -> list[ResultRef]:
    deadline = Deadline(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=result.kind,
        due_date=result.due_date,
        rule_id=result.rule_id,
        rule_inputs=result.rule_inputs,
        source_decision_id=source.id,
        status=DeadlineStatus.PROPOSED,
    )
    await DeadlineRepository(ctx.session, ctx.cipher).add(deadline)
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    payload = DeadlineFoundPayload(
        deadline=about,
        due_date=result.due_date,
        source_decision=_decision_ref(source),
        assumptions=result.assumptions,
    )
    related = [about, *(_decision_ref(row) for row in rows)]
    # A new deadline, so no open card can say the same yet.
    finding = await add_system_finding(ctx, payload, Severity.ATTENTION, related)
    assert finding is not None
    return [deadline_ref(deadline), finding_ref(finding)]


async def propose_study_aid_return(ctx: CommandContext, year: int) -> Deadline:
    """Propose the date by which `year`'s study aid can be returned (the rules table's fixed
    date, ADR-0034, 5). The caller adds the finding that points to it."""
    rule = STUDY_AID_RETURN
    due = fixed_due_date(rule, year)
    deadline = Deadline(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=rule.kind,
        due_date=due,
        rule_id=rule.id,
        rule_inputs={
            "table_version": TABLE_VERSION,
            "aid_year": year,
            "last_day": due.isoformat(),
            "assumptions": [],
        },
        status=DeadlineStatus.PROPOSED,
    )
    await DeadlineRepository(ctx.session, ctx.cipher).add(deadline)
    return deadline


def _decision_ref(decision: Decision) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=decision.id)


async def load_deadline(ctx: CommandContext, deadline_id: UUID) -> Deadline:
    deadline = await DeadlineRepository(ctx.session, ctx.cipher).get_for_update(deadline_id)
    if deadline is None:
        raise NotFoundError(f"no deadline {deadline_id} for this user")
    return deadline


async def resolve_deadline(
    ctx: CommandContext, command: str, deadline_id: UUID, target: DeadlineStatus
) -> list[ResultRef]:
    """Move the deadline to `target` for the user; for an agent, only propose `command`.

    The agent's call is checked like the user's, so the inbox never gets a proposal for a
    deadline that doesn't exist or can't make that step.
    """
    await lock_case_file(ctx)
    deadline = await load_deadline(ctx, deadline_id)
    status = DEADLINE_LIFECYCLE.transition(deadline.status, target)
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    if ctx.proposing:
        proposal = await record_proposal(
            ctx, command, {"deadline_id": str(deadline.id)}, related=[about]
        )
        return [proposal]
    return await settle(ctx, command, deadline, status)


async def settle(
    ctx: CommandContext, command: str, deadline: Deadline, status: DeadlineStatus
) -> list[ResultRef]:
    """Store the locked deadline in its new, already checked `status`; clear its findings from
    the inbox as `command` answers them and bring its reminders in line."""
    about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
    changed = deadline.evolve(status=status, updated_at=touched_at(ctx, deadline))
    await DeadlineRepository(ctx.session, ctx.cipher).update(changed)
    cleared = await _clear_inbox(ctx, about, command)
    return [deadline_ref(changed), *cleared, *await _sync_reminders(ctx, changed, about)]


async def _sync_reminders(
    ctx: CommandContext, deadline: Deadline, about: ObjectRef
) -> list[ResultRef]:
    """A tracked deadline gets its reminders; one no longer tracked loses those not yet sent
    (ADR-0019)."""
    if deadline.status is DeadlineStatus.TRACKED:
        return await reminders.schedule(ctx, about, deadline.due_date)
    return await reminders.cancel(ctx, about)


def _asked_for(finding: Finding, about: ObjectRef) -> str | None:
    """The deadline command this finding asks the user for, if it is about this deadline."""
    payload = finding.payload
    if isinstance(payload, DeadlineFoundPayload | IncomeLimitAtRiskPayload):
        # The card the deadline engine (or the study aid's recompute) leaves: it waits for "Track".
        return TRACK_DEADLINE if payload.deadline == about else None
    if isinstance(payload, AgentProposalPayload) and payload.command in _PROPOSABLE:
        return payload.command if payload.input == {"deadline_id": str(about.id)} else None
    return None


async def _clear_inbox(ctx: CommandContext, about: ObjectRef, command: str) -> list[ResultRef]:
    """The user has decided: findings that asked for `command` are accepted, the deadline's
    other cards and proposals are dismissed."""
    refs: list[ResultRef] = []
    findings = FindingRepository(ctx.session, ctx.cipher)
    for finding in await findings.list_new_about_for_update(about):
        asked = _asked_for(finding, about)
        if asked is None:
            continue
        outcome = FindingStatus.ACCEPTED if asked == command else FindingStatus.DISMISSED
        refs.append(finding_ref(await resolve_finding(ctx, finding, outcome)))
    return refs
