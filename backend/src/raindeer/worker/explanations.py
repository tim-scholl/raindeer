"""The explainer job (ADR-0024, task 7.12). Procrastinate wiring is in `raindeer.worker.tasks`.

`run_explanation` explains one `preparing` explanation and records the outcome with
`record_explanation` as the system actor `explainer`; an explanation recorded already, or one
whose user is gone, is left alone. Its logs carry ids, reason codes and error types, never a
value from the case file or the model's text.

Failures: an answer that fails validation twice, or a headline the verifier removes, fails the
explanation at once (`invalid_answer`, `headline_removed`), and so does a request the gateway
refuses or a spent budget (`models_unavailable`): a retry would meet the same. Anything else (an
unavailable model, the database down, a bug) is raised for the queue to retry, as
`ExplainRetryError` without the cause's message; on the last attempt the explanation fails with
`models_unavailable` for an unavailable model, `explainer_failed` for any other cause.
"""

from uuid import UUID

import structlog

from raindeer.agents.explainer import (
    DecisionGoneError,
    Explained,
    ExplainerModels,
    NotExplained,
    explain,
)
from raindeer.commands._explanations import EXPLAIN_JOB
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.db.repositories import DecisionRepository, ExplanationRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Decision, Explanation
from raindeer.domain.statuses import ExplanationFailure, ExplanationStatus
from raindeer.llm.errors import EgressRefusedError, ModelRequestError, ModelUnavailableError
from raindeer.queries._view import ViewNotFoundError, open_view

logger = structlog.get_logger(__name__)


class ExplainRetryError(Exception):
    """Raised for the queue to retry the job; names the cause's type only."""


async def run_explanation(
    services: CommandServices,
    models: ExplainerModels,
    explanation_id: UUID,
    user_id: UUID,
    *,
    last_attempt: bool,
) -> None:
    log = logger.bind(explanation_id=str(explanation_id), user_id=str(user_id))
    correlation_id = new_id()
    try:
        found = await _load(services, explanation_id, user_id)
        if found is None:
            log.info("explanation_not_needed")
            return
        explanation, decision = found
        outcome = await explain(
            services,
            models,
            decision=decision,
            locale=explanation.locale,
            as_of=explanation.as_of,
            user_id=user_id,
            explanation_id=explanation_id,
            correlation_id=correlation_id,
        )
    except (ObjectNotFoundError, ViewNotFoundError, DecisionGoneError):
        # The user deleted the account, and the explanation with it.
        log.info("explanation_gone")
        return
    except (ModelRequestError, EgressRefusedError) as error:
        log.warning("explanation_refused", error=type(error).__name__)
        outcome = NotExplained(ExplanationFailure.MODELS_UNAVAILABLE)
    except Exception as error:
        # Broad on purpose: every other cause is retried, and the last attempt must record one.
        if not last_attempt:
            log.warning("explanation_retry", error=type(error).__name__)
            raise ExplainRetryError(type(error).__name__) from None
        reason = (
            ExplanationFailure.MODELS_UNAVAILABLE
            if isinstance(error, ModelUnavailableError)
            else ExplanationFailure.EXPLAINER_FAILED
        )
        log.warning("explanation_gave_up", error=type(error).__name__, reason=reason.value)
        outcome = NotExplained(reason)
    try:
        await _record(services, explanation_id, user_id, correlation_id, outcome)
    except Exception as error:
        # Recording failed (the database, or content the command refuses): retried, and on the
        # last attempt recorded as failed, so the explanation never stays `preparing`.
        if not last_attempt or isinstance(outcome, NotExplained):
            log.warning("explanation_not_recorded", error=type(error).__name__)
            raise ExplainRetryError(type(error).__name__) from None
        log.warning("explanation_not_recorded_gave_up", error=type(error).__name__)
        failed = NotExplained(ExplanationFailure.EXPLAINER_FAILED)
        await _record(services, explanation_id, user_id, correlation_id, failed)


async def _load(
    services: CommandServices, explanation_id: UUID, user_id: UUID
) -> tuple[Explanation, Decision] | None:
    """The explanation and its decision while it is `preparing`; None once it was recorded."""
    async with open_view(services, user_id) as view:
        explanation = await view.repo(ExplanationRepository).get(explanation_id)
        if explanation is None:
            raise ViewNotFoundError(f"no explanation {explanation_id}")
        if explanation.status is not ExplanationStatus.PREPARING:
            return None
        decision = await view.repo(DecisionRepository).get(explanation.decision_id)
        if decision is None:
            raise ViewNotFoundError(f"no decision {explanation.decision_id}")
    return explanation, decision


async def _record(
    services: CommandServices,
    explanation_id: UUID,
    user_id: UUID,
    correlation_id: UUID,
    outcome: Explained | NotExplained,
) -> None:
    input: dict[str, object] = {"explanation_id": str(explanation_id)}
    if isinstance(outcome, Explained):
        input["content"] = outcome.content.model_dump(mode="json")
        input["verifier_alias"] = outcome.verifier_alias.value
    else:
        input["failure_reason"] = outcome.reason.value
    try:
        await dispatch(
            services,
            "record_explanation",
            input,
            actor=Actor.system(EXPLAIN_JOB),
            user_id=user_id,
            # Each run records its own outcome; a rerun must not replay an earlier one.
            idempotency_key=new_id(),
            correlation_id=correlation_id,
        )
    except TransitionNotAllowedError:
        # Another run of the job recorded it first.
        logger.info("explanation_record_refused", explanation_id=str(explanation_id))
        return
    except ObjectNotFoundError:
        logger.info("explanation_gone", explanation_id=str(explanation_id))
        return
    status = "ready" if isinstance(outcome, Explained) else "failed"
    reason = None if isinstance(outcome, Explained) else outcome.reason.value
    logger.info(
        "explanation_recorded", explanation_id=str(explanation_id), status=status, reason=reason
    )
