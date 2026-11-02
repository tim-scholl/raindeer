"""The intake job and its sweeper (ADR-0015). Procrastinate wiring is in `raindeer.worker.tasks`.

`run_intake` takes one document through intake as the system actor `intake`: it starts the
document, reads and decrypts its file, runs `intake.pipeline`, and records the outcome with
`record_extraction` or `fail_document`. It writes nothing else. Its logs carry ids, reason codes
and error types, never a value from the document.

Failures: the pipeline's typed failures, and an extraction `record_extraction` refuses, end the
document `failed` at once. Anything else (a model
that is unavailable, the database or the store down, a bug) is raised for the queue to retry with
backoff, as `IntakeRetryError` without the cause's message; on the last attempt the document fails
with `models_unavailable`, or `extraction_failed` for any other cause (owner, task 3.11). A spent
gateway budget is one of the pipeline's typed failures: `models_unavailable` at once (task 7.4b).

`sweep` puts a dead worker's jobs back in the queue, then queues the job again for documents
whose job was lost: still `received` after `RECEIVED_GRACE`, or `parsing` after `PARSING_GRACE`,
unless a job for the document is waiting or running.
"""

import traceback
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, Protocol
from uuid import UUID

import structlog

from raindeer.commands._framework import (
    HELSINKI,
    Actor,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands._intake import INTAKE_JOB, INTAKE_TASK, intake_lock
from raindeer.db.repositories import DocumentRepository
from raindeer.db.repositories.intake import pending_documents
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.intake.extract import TextExtraction
from raindeer.intake.pipeline import IntakeFailure, IntakeModels, run_pipeline
from raindeer.llm.errors import ModelUnavailableError
from raindeer.queries._view import ViewNotFoundError, open_view
from raindeer.queries.documents import read_document_file

logger = structlog.get_logger(__name__)

RECEIVED_GRACE: Final = timedelta(minutes=2)
PARSING_GRACE: Final = timedelta(minutes=30)
# Frames of a failure's traceback logged with it: where, never what.
_LOGGED_FRAMES: Final = 5


class IntakeRetryError(Exception):
    """Raised for the queue to retry the job; names the cause's type only (Procrastinate logs
    a failed job's exception, and a cause's message could quote the document)."""


@dataclass(frozen=True, slots=True)
class _File:
    data: bytes
    mime: str
    received_on: date


@dataclass(frozen=True, slots=True)
class _Run:
    services: CommandServices
    document_id: UUID
    user_id: UUID
    correlation_id: UUID

    async def command(self, name: str, input: dict[str, Any]) -> None:
        await dispatch(
            self.services,
            name,
            {"document_id": str(self.document_id), **input},
            actor=Actor.system(INTAKE_JOB),
            user_id=self.user_id,
            # Each step is its own change; a rerun of the job must not replay an earlier one.
            idempotency_key=new_id(),
            correlation_id=self.correlation_id,
        )

    def log(self, event: str, **fields: Any) -> None:
        logger.info(event, document_id=str(self.document_id), user_id=str(self.user_id), **fields)


async def run_intake(
    services: CommandServices,
    models: IntakeModels,
    document_id: UUID,
    user_id: UUID,
    *,
    last_attempt: bool,
) -> None:
    """One run of the intake job for a document; see the module docstring."""
    run = _Run(services, document_id, user_id, new_id())
    try:
        await _intake(run, models)
        return
    except (ObjectNotFoundError, ViewNotFoundError):
        # The user deleted the account, and the document with it.
        run.log("intake_document_gone")
        return
    except Exception as error:
        # Broad on purpose: every cause is retried, and the last attempt must record a reason.
        if not last_attempt:
            run.log("intake_retry", error=type(error).__name__, where=_frames(error))
            raise IntakeRetryError(type(error).__name__) from None
        reason = (
            DocumentFailureReason.MODELS_UNAVAILABLE
            if isinstance(error, ModelUnavailableError)
            else DocumentFailureReason.EXTRACTION_FAILED
        )
        run.log(
            "intake_gave_up", error=type(error).__name__, where=_frames(error), reason=reason.value
        )
    # Outside the handler, so a failure to record it doesn't carry the first error along.
    try:
        await _record(run, IntakeFailure(reason))
    except Exception as error:
        # The document stays as it is; the sweeper queues it again (ADR-0015).
        run.log("intake_failure_not_recorded", error=type(error).__name__, where=_frames(error))
        raise IntakeRetryError(type(error).__name__) from None


async def _intake(run: _Run, models: IntakeModels) -> None:
    try:
        await run.command("start_document_intake", {})
    except TransitionNotAllowedError:
        # Already extracted, reviewed or failed: another run finished it.
        run.log("intake_not_needed")
        return
    file = await _read_file(run)
    if file is None:
        outcome: TextExtraction | IntakeFailure = IntakeFailure(DocumentFailureReason.UNREADABLE)
    else:
        outcome = await run_pipeline(
            models,
            file.data,
            file.mime,
            received_on=file.received_on,
            correlation_id=str(run.correlation_id),
        )
    await _record(run, outcome)


async def _read_file(run: _Run) -> _File | None:
    """The decrypted file; None when its object is gone."""
    async with open_view(run.services, run.user_id) as view:
        document = await view.repo(DocumentRepository).get(run.document_id)
        if document is None:
            raise ViewNotFoundError(f"no document {run.document_id}")
        data = await read_document_file(view, run.services.document_store, document)
    if data is None:
        return None
    return _File(data, document.mime, document.received_at.astimezone(HELSINKI).date())


async def _record(run: _Run, outcome: TextExtraction | IntakeFailure) -> None:
    try:
        if isinstance(outcome, TextExtraction):
            try:
                await run.command("record_extraction", _extraction_input(outcome))
            except InvalidInputError as error:
                # The answer passed validation but not the command's checks; a retry would
                # read it again the same way, so the document fails now.
                run.log("intake_extraction_refused", errors=_error_types(error))
                outcome = IntakeFailure(
                    DocumentFailureReason.EXTRACTION_FAILED, outcome.document_type
                )
            else:
                run.log(
                    "intake_extracted",
                    document_type=outcome.document_type.value,
                    parse_path=outcome.parse_path.value,
                    issues=len(outcome.issues),
                )
                return
        await run.command("fail_document", _failure_input(outcome))
        run.log("intake_failed", reason=outcome.reason.value)
    except TransitionNotAllowedError:
        # Another run of the job recorded the document first, or it was never started.
        run.log("intake_record_refused")


def _error_types(error: InvalidInputError) -> list[str]:
    """The refusal's error types only; its locations can hold list indices but no values."""
    return sorted({str(e["type"]) for e in error.errors})


def _failure_input(failure: IntakeFailure) -> dict[str, Any]:
    document_type = failure.document_type.value if failure.document_type else None
    return {"reason": failure.reason.value, "document_type": document_type}


def _extraction_input(extraction: TextExtraction) -> dict[str, Any]:
    return {
        "document_type": extraction.document_type.value,
        "payload": extraction.payload.model_dump(mode="json"),
        "issues": [issue.model_dump(mode="json") for issue in extraction.issues],
        "model_alias": extraction.alias.value,
        "prompt_version": f"{extraction.prompt_name}/{extraction.prompt_version}",
        "parse_path": extraction.parse_path.value,
    }


def _frames(error: BaseException) -> list[str]:
    """`module:function:line` of the innermost frames; no message, no locals."""
    frames = traceback.extract_tb(error.__traceback__)[-_LOGGED_FRAMES:]
    return [f"{frame.filename.rsplit('/', 1)[-1]}:{frame.name}:{frame.lineno}" for frame in frames]


# --- The sweeper ----------------------------------------------------------------------------


class JobLookup(Protocol):
    async def has_open_job(self, lock: str) -> bool:
        """Whether a job with this queueing lock is waiting or running."""
        ...

    async def retry_stalled(self, task: str) -> int:
        """Put `task`'s jobs whose worker died back in the queue; returns how many."""
        ...


async def sweep(services: CommandServices, lookup: JobLookup) -> int:
    """Queue the intake job for documents whose job was lost; returns how many were queued.

    First the jobs of a worker that died go back in the queue: Procrastinate leaves them running
    for good, and a running job keeps its document out of the sweep. Then a document whose job is
    waiting (a retry included) or running is left alone: a second job would also collide with the
    waiting one's lock when Procrastinate schedules its retry.
    """
    stalled = await lookup.retry_stalled(INTAKE_TASK)
    now = services.clock.now()
    async with services.session_factory() as session:
        pending = await pending_documents(
            session, received_before=now - RECEIVED_GRACE, parsing_before=now - PARSING_GRACE
        )
    queued = 0
    for document in pending:
        lock = intake_lock(document.document_id)
        if await lookup.has_open_job(lock):
            continue
        args = {"document_id": str(document.document_id), "user_id": str(document.user_id)}
        await services.jobs.defer(INTAKE_TASK, args, lock=lock)
        queued += 1
    logger.info("intake_sweep", stalled=stalled, pending=len(pending), queued=queued)
    return queued
