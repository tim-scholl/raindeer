"""What the explanation commands share (ADR-0024, task 7.12): the job, its lock, the prompt
version an explanation is stored under, and the day its sections are served on.

`request_explanation` queues `explain_decision` after commit; the job runs the explainer and the
verifier and stores the outcome with `record_explanation` as the system actor `explainer`.
"""

from datetime import date
from typing import Final
from uuid import UUID

from raindeer.commands._framework import CommandContext
from raindeer.domain.models import Decision, Explanation
from raindeer.domain.refs import ObjectType, ResultRef

EXPLAIN_TASK: Final = "raindeer.worker.explain_decision"
# The system actor's name on the job's events.
EXPLAIN_JOB: Final = "explainer"
# The explainer's prompt; a new version means a new explanation on the next request.
EXPLAIN_PROMPT: Final = ("explain_decision", "v1")
PROMPT_VERSION: Final = f"{EXPLAIN_PROMPT[0]}/{EXPLAIN_PROMPT[1]}"


def explanation_lock(explanation_id: UUID) -> str:
    """The queueing lock: one waiting job per explanation."""
    return f"{EXPLAIN_TASK}:{explanation_id}"


def request_explainer(ctx: CommandContext, explanation_id: UUID) -> None:
    ctx.defer_after_commit(
        EXPLAIN_TASK,
        {"explanation_id": str(explanation_id), "user_id": str(ctx.user_id)},
        lock=explanation_lock(explanation_id),
    )


def explained_as_of(decision: Decision) -> date | None:
    """The day a decision's legal basis is cited as of: the start of its period, or its decision
    date without one (owner, 2026-11-02). A period that spans a change in the law is cited as of
    its start, a known simplification (ADR-0024)."""
    if decision.period is not None:
        return decision.period.start
    return decision.decision_date


def explanation_ref(explanation: Explanation) -> ResultRef:
    return ResultRef(
        type=ObjectType.EXPLANATION, id=explanation.id, status=explanation.status.value
    )
