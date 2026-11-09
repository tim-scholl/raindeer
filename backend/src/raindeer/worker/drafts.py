"""The drafter job (ADR-0025 amendment 2026-11-02, task 7.14). Procrastinate wiring is in
`raindeer.worker.tasks`.

`run_draft_text` drafts one draft whose text is `preparing` and records the outcome with
`record_draft_text` as the system actor `drafter`; a draft recorded already, or one whose user is
gone, is left alone. A draft submitted or discarded meanwhile is recorded as `draft_closed`
without calling a model. Its logs carry ids, reason codes and error types, never a value from the
case file or the model's text.

Failures, as for the explainer: an answer that fails validation twice, or a required field the
verifier empties, fails the text at once (`invalid_answer`, `field_removed`), and so does a request
the gateway refuses or a spent budget (`models_unavailable`). Anything else is raised for the
queue to retry, as `DraftRetryError` without the cause's message; on the last attempt the text
fails with `models_unavailable` for an unavailable model, `drafter_failed` for any other cause.
"""

from typing import Final
from uuid import UUID

import structlog

from raindeer.agents.drafter import Drafted, NotDrafted, draft_text
from raindeer.agents.explainer import DecisionGoneError, ExplainerModels
from raindeer.commands._draft_text import DRAFT_JOB
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.db.repositories import DecisionRepository, DraftRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import DraftStatus, DraftTextFailure, DraftTextStatus
from raindeer.drafts.catalog import DraftSpec, draft_specs
from raindeer.llm.errors import EgressRefusedError, ModelRequestError, ModelUnavailableError
from raindeer.queries._view import ViewNotFoundError, open_view

logger = structlog.get_logger(__name__)

_OPEN: Final = frozenset({DraftStatus.DRAFTING, DraftStatus.READY})


class DraftRetryError(Exception):
    """Raised for the queue to retry the job; names the cause's type only."""


async def run_draft_text(
    services: CommandServices,
    models: ExplainerModels,
    draft_id: UUID,
    user_id: UUID,
    *,
    last_attempt: bool,
) -> None:
    log = logger.bind(draft_id=str(draft_id), user_id=str(user_id))
    correlation_id = new_id()
    outcome: Drafted | NotDrafted
    try:
        found = await _load(services, draft_id, user_id)
        if found is None:
            log.info("draft_text_not_needed")
            return
        draft, spec, decision = found
        if draft.status not in _OPEN:
            outcome = NotDrafted(DraftTextFailure.DRAFT_CLOSED)
        else:
            outcome = await draft_text(
                services,
                models,
                draft=draft,
                spec=spec,
                decision=decision,
                user_id=user_id,
                correlation_id=correlation_id,
            )
    except (ObjectNotFoundError, ViewNotFoundError, DecisionGoneError):
        # The user deleted the account, and the draft with it.
        log.info("draft_text_gone")
        return
    except (ModelRequestError, EgressRefusedError) as error:
        log.warning("draft_text_refused", error=type(error).__name__)
        outcome = NotDrafted(DraftTextFailure.MODELS_UNAVAILABLE)
    except Exception as error:
        # Broad on purpose: every other cause is retried, and the last attempt must record one.
        if not last_attempt:
            log.warning("draft_text_retry", error=type(error).__name__)
            raise DraftRetryError(type(error).__name__) from None
        reason = (
            DraftTextFailure.MODELS_UNAVAILABLE
            if isinstance(error, ModelUnavailableError)
            else DraftTextFailure.DRAFTER_FAILED
        )
        log.warning("draft_text_gave_up", error=type(error).__name__, reason=reason.value)
        outcome = NotDrafted(reason)
    try:
        await _record(services, draft_id, user_id, correlation_id, outcome)
    except Exception as error:
        # Recording failed (the database, or fields the command refuses): retried, and on the
        # last attempt recorded as failed, so the text never stays `preparing`.
        # A failure that can't be recorded either leaves the text `preparing`; a request after
        # `REQUEUE_AFTER` queues the job again, until then drafted fields take no edits.
        if not last_attempt or isinstance(outcome, NotDrafted):
            log.warning("draft_text_not_recorded", error=type(error).__name__)
            raise DraftRetryError(type(error).__name__) from None
        log.warning("draft_text_not_recorded_gave_up", error=type(error).__name__)
        failed = NotDrafted(DraftTextFailure.DRAFTER_FAILED)
        await _record(services, draft_id, user_id, correlation_id, failed)


async def _load(
    services: CommandServices, draft_id: UUID, user_id: UUID
) -> tuple[Draft, DraftSpec, Decision] | None:
    """The draft, its spec and its source decision while its text is `preparing`; None once the
    outcome was recorded."""
    async with open_view(services, user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_id)
        if draft is None:
            raise ViewNotFoundError(f"no draft {draft_id}")
        if draft.text_status is not DraftTextStatus.PREPARING:
            return None
        source = draft.source_object
        if source is None or source.type is not ObjectType.DECISION:
            # generate_draft_text refuses such a draft; one can't get here without a bug.
            raise ValueError("the draft has no source decision")
        decision = await view.repo(DecisionRepository).get(source.id)
        if decision is None:
            raise ViewNotFoundError(f"no decision {source.id}")
    spec = draft_specs().get(draft.type)
    if spec is None:
        raise ValueError("the draft's type has no spec")
    return draft, spec, decision


async def _record(
    services: CommandServices,
    draft_id: UUID,
    user_id: UUID,
    correlation_id: UUID,
    outcome: Drafted | NotDrafted,
) -> None:
    input: dict[str, object] = {"draft_id": str(draft_id)}
    if isinstance(outcome, Drafted):
        input["fields"] = {
            name: field.model_dump(mode="json") for name, field in outcome.fields.items()
        }
        input["verifier_alias"] = outcome.verifier_alias.value
    else:
        input["failure_reason"] = outcome.reason.value
    try:
        result = await dispatch(
            services,
            "record_draft_text",
            input,
            actor=Actor.system(DRAFT_JOB),
            user_id=user_id,
            # Each run records its own outcome; a rerun must not replay an earlier one.
            idempotency_key=new_id(),
            correlation_id=correlation_id,
        )
    except TransitionNotAllowedError:
        # Another run of the job recorded it first.
        logger.info("draft_text_record_refused", draft_id=str(draft_id))
        return
    except ObjectNotFoundError:
        logger.info("draft_text_gone", draft_id=str(draft_id))
        return
    reason = None if isinstance(outcome, Drafted) else outcome.reason.value
    logger.info(
        "draft_text_recorded",
        draft_id=str(draft_id),
        drafted=isinstance(outcome, Drafted),
        reason=reason,
        result=len(result.objects),
    )
