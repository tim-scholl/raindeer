"""What the obligation commands share (ADR-0019): result refs, loading, and the next due date.

Occurrences come from the recurrence engine, counted from the obligation's `dtstart` (its first
due date). The commands that set a due date schedule that date's reminders in their own
transaction.
"""

from datetime import date, timedelta
from uuid import UUID

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import NotFoundError, ObligationRepository
from raindeer.domain.models import Obligation
from raindeer.domain.recurrence import parse_recurrence
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.engines.deadlines.recurrence import next_occurrence, occurrences


def obligation_ref(obligation: Obligation) -> ResultRef:
    return ResultRef(type=ObjectType.OBLIGATION, id=obligation.id, status=obligation.status.value)


def about(obligation: Obligation) -> ObjectRef:
    return ObjectRef(type=ObjectType.OBLIGATION, id=obligation.id)


async def load_obligation(ctx: CommandContext, obligation_id: UUID) -> Obligation:
    obligation = await ObligationRepository(ctx.session, ctx.cipher).get_for_update(obligation_id)
    if obligation is None:
        raise NotFoundError(f"no obligation {obligation_id} for this user")
    return obligation


def is_occurrence(recurrence: str, first_due: date) -> bool:
    """Whether a rule counted from `first_due` falls on `first_due` itself.

    Raises `ValueError` for a rule the engine refuses from that day (a monthly rule without
    `BYMONTHDAY` after the 28th).
    """
    rule = parse_recurrence(recurrence)
    return occurrences(rule, first_due, (first_due, first_due)) == (first_due,)


def due_from(obligation: Obligation, today: date) -> date:
    """The obligation's first occurrence on or after `today`. Occurrences the daily job didn't
    get to are skipped: phase 4 has no per-occurrence completion."""
    rule = parse_recurrence(obligation.recurrence)
    return next_occurrence(rule, obligation.dtstart, today - timedelta(days=1))
