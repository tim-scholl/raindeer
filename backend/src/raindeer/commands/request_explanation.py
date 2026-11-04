"""request_explanation: ask for a decision's explanation in a locale (user only, ADR-0024).

Creates the explanation as `preparing` and queues the explainer after commit, unless one for
that decision, locale and prompt version is `preparing` or `ready`: that one is returned. A
`preparing` one older than `REQUEUE_AFTER` has its job queued again, so a job lost with its
worker runs after all; a younger one is left to its job, which may be running (the queue's lock
covers only a waiting job, and two runs would pay for the models twice). The job does nothing
once the explanation is recorded. A `failed` one stays, and the request starts a new one. Only
a decision in force (active or superseded) is explained: a proposed one isn't reviewed yet.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Final
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._explanations import (
    PROMPT_VERSION,
    explained_as_of,
    explanation_ref,
    request_explainer,
)
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import DecisionRepository, ExplanationRepository, NotFoundError
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.models import Explanation
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DecisionStatus, ExplanationStatus

_NAME = "request_explanation"
_IN_FORCE = frozenset({DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED})
# Longer than a run with its retries takes: the explain call, up to 19 judge calls and about
# 30 s of retry waits.
REQUEUE_AFTER: Final = timedelta(minutes=10)


class RequestExplanation(CommandInput):
    decision_id: UUID
    locale: Locale


@command(_NAME, input=RequestExplanation, actors={ActorKind.USER})
async def request_explanation(
    ctx: CommandContext, input: RequestExplanation
) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    decision = await DecisionRepository(ctx.session, ctx.cipher).get(input.decision_id)
    if decision is None:
        raise NotFoundError(f"no decision {input.decision_id} for this user")
    as_of = explained_as_of(decision)
    if decision.status not in _IN_FORCE or as_of is None:
        raise InvalidInputError(_NAME, [{"loc": ["decision_id"], "type": "not_in_force"}])
    repository = ExplanationRepository(ctx.session, ctx.cipher)
    current = await repository.current_for_update(decision.id, input.locale, PROMPT_VERSION)
    if current is not None:
        stale = ctx.now - current.updated_at >= REQUEUE_AFTER
        if current.status is ExplanationStatus.PREPARING and stale:
            request_explainer(ctx, current.id)
        return [explanation_ref(current)]
    explanation = Explanation(
        id=new_id(),
        user_id=ctx.user_id,
        decision_id=decision.id,
        locale=input.locale,
        prompt_version=PROMPT_VERSION,
        as_of=as_of,
        status=ExplanationStatus.PREPARING,
        created_at=ctx.now,
        updated_at=ctx.now,
        origin_event_id=ctx.event_id,
    )
    await repository.add(explanation)
    request_explainer(ctx, explanation.id)
    return [explanation_ref(explanation)]
