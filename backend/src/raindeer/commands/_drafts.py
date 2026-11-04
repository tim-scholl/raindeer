"""What the draft commands share: loading a draft, naming it in a result, and its body.

A draft is something the user sends themselves; rAIndeer never submits it. Its status records
how far the user has got, which is why only the user advances it.
"""

from typing import Any, Final
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import DecisionRepository, DraftRepository, NotFoundError
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import DecisionStatus
from raindeer.drafts.catalog import DraftSpec, SourceSpec
from raindeer.drafts.render import draft_slots, render_body

# A decision a letter can answer or report on: reviewed, with its benefit and date.
_IN_FORCE: Final = frozenset({DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED})


def draft_ref(draft: Draft) -> ResultRef:
    return ResultRef(type=ObjectType.DRAFT, id=draft.id, status=draft.status.value)


async def load_draft(ctx: CommandContext, draft_id: UUID) -> Draft:
    """The user's draft, locked for this command: user row first, then the draft (ADR-0008)."""
    await lock_case_file(ctx)
    draft = await DraftRepository(ctx.session, ctx.cipher).get_for_update(draft_id)
    if draft is None:
        raise NotFoundError(f"no draft {draft_id} for this user")
    return draft


def body_of(spec: DraftSpec, draft: Draft, decision: Decision | None) -> str:
    """The body for the draft's fields as they are now; `decision` is its source decision."""
    slots = {} if decision is None else draft_slots(decision)
    benefit = None if decision is None else decision.benefit
    return render_body(spec, draft.language, draft.fields, slots, benefit)


async def source_decision(ctx: CommandContext, draft: Draft) -> Decision | None:
    """The decision the draft starts from, read again so the body shows its current values."""
    source = draft.source_object
    if source is None or source.type is not ObjectType.DECISION:
        return None
    decision = await DecisionRepository(ctx.session, ctx.cipher).get(source.id)
    if decision is None:
        raise NotFoundError(f"no decision {source.id} for this user")
    return decision


def _refusal(loc: list[str], type: str) -> dict[str, Any]:
    return {"loc": loc, "type": type}


def source_problem(
    spec: DraftSpec, source_type: ObjectType | None, decision: Decision | None
) -> dict[str, Any] | None:
    """Why the source breaks the spec's source conditions (ADR-0025), as a location and an
    error type; None if it meets them. `decision` is the source when it is a decision."""
    if not spec.sources:
        return None if source_type is None else _refusal(["source_object"], "not_allowed")
    if source_type is None:
        return _refusal(["source_object"], "missing")
    matching = [s for s in spec.sources if s.object_type is source_type]
    if not matching:
        return _refusal(["source_object", "type"], "not_allowed")
    if decision is None:
        return None
    if decision.status not in _IN_FORCE:
        return _refusal(["source_object"], "not_in_force")
    problems = [_decision_problem(condition, decision) for condition in matching]
    if None in problems:
        return None
    return _refusal(["source_object"], str(problems[0]))


def _decision_problem(condition: SourceSpec, decision: Decision) -> str | None:
    route = None if decision.appeal is None else decision.appeal.type
    if condition.appeal_type is not None and route is not condition.appeal_type:
        return "wrong_appeal_route"
    if decision.benefit not in condition.benefits:
        return "benefit_not_covered"
    return None
