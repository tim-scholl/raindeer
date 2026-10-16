"""Worker tasks. Registered per app instance, so tests can build apps with their own
settings (a Procrastinate Blueprint is mutated when added and can't be shared).

Job arguments and return values are ids and plain flags only, never document text or
personal data: Procrastinate stores them unencrypted and logs them when a job fails.

Tasks that write run commands as the system actor; the worker passes its `CommandServices`
in the job context under `SERVICES`, and what the intake job calls under `INTAKE_MODELS`.
"""

from typing import Final
from uuid import UUID

import structlog
from procrastinate import App, JobContext, RetryStrategy, builtin_tasks

from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.commands._intake import INTAKE_TASK
from raindeer.domain.ids import new_id
from raindeer.intake.pipeline import IntakeModels
from raindeer.worker.intake import run_intake, sweep
from raindeer.worker.queue import ProcrastinateJobLookup

logger = structlog.get_logger(__name__)

HEARTBEAT_TASK = "raindeer.worker.heartbeat"
SWEEP_TASK = "raindeer.worker.sweep_documents"
REMOVE_OLD_JOBS_TASK = "raindeer.worker.remove_old_jobs"
SERVICES = "command_services"
INTAKE_MODELS = "intake_models"

# Retries after the first run: waits of 3, 9, 27, ... 2187 s, about 55 minutes in all (ADR-0015:
# "about an hour" for an unavailable model). The last run fails the document instead.
INTAKE_RETRIES: Final = 7
INTAKE_RETRY = RetryStrategy(max_attempts=INTAKE_RETRIES, exponential_wait=3)
# Finished jobs, failed ones included, are kept this long; they hold ids only (owner, task 3.11).
FINISHED_JOB_HOURS: Final = 72


def register(app: App) -> None:
    @app.periodic(cron="* * * * *")
    @app.task(name=HEARTBEAT_TASK, queueing_lock=HEARTBEAT_TASK)
    async def heartbeat(timestamp: int) -> None:
        """Logs once a minute; proves the worker picks up periodic jobs from Postgres."""
        logger.info("worker_heartbeat", scheduled_for=timestamp)

    # Retried for about a minute (waits 2, 4, 8, 16 s): there is no sweeper for this job, so
    # a run that fails for good waits for the next income or decision change.
    @app.task(
        name=CROSSCHECK_TASK,
        pass_context=True,
        retry=RetryStrategy(max_attempts=4, exponential_wait=2),
    )
    async def crosscheck(context: JobContext, user_id: str) -> None:
        await run_crosscheck(_services(context), UUID(user_id))

    @app.task(name=INTAKE_TASK, pass_context=True, retry=INTAKE_RETRY)
    async def intake_document(context: JobContext, document_id: str, user_id: str) -> None:
        await run_intake(
            _services(context),
            _intake_models(context),
            UUID(document_id),
            UUID(user_id),
            last_attempt=is_last_intake_attempt(context.job.attempts),
        )

    @app.periodic(cron="*/5 * * * *")
    @app.task(name=SWEEP_TASK, queueing_lock=SWEEP_TASK, pass_context=True)
    async def sweep_documents(context: JobContext, timestamp: int) -> None:
        """Queues intake again for documents whose job was lost (ADR-0015)."""
        await sweep(_services(context), ProcrastinateJobLookup(context.app))

    @app.periodic(cron="0 3 * * *")
    @app.task(name=REMOVE_OLD_JOBS_TASK, queueing_lock=REMOVE_OLD_JOBS_TASK, pass_context=True)
    async def remove_old_jobs(context: JobContext, timestamp: int) -> None:
        """Deletes finished jobs, the heartbeats included, once they are old (task 3.11)."""
        await builtin_tasks.remove_old_jobs(
            context,
            max_hours=FINISHED_JOB_HOURS,
            remove_failed=True,
            remove_cancelled=True,
            remove_aborted=True,
        )


def is_last_intake_attempt(attempts: int) -> bool:
    """`attempts` counts the earlier runs; `INTAKE_RETRY` retries no more after this one."""
    return attempts >= INTAKE_RETRIES


async def run_crosscheck(services: CommandServices, user_id: UUID) -> None:
    """Run the income cross-check for one user; a user deleted since is skipped.

    Each run recomputes from scratch, so it takes a new idempotency key: a rerun after a
    failure, or for a later change, must not replay an earlier run.
    """
    try:
        await dispatch(
            services,
            "record_crosscheck",
            {},
            actor=Actor.system(CROSSCHECK_JOB),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    except ObjectNotFoundError:
        logger.info("crosscheck_user_gone", user_id=str(user_id))


def _services(context: JobContext) -> CommandServices:
    services = context.additional_context.get(SERVICES)
    if not isinstance(services, CommandServices):
        raise RuntimeError("the worker runs without command services")
    return services


def _intake_models(context: JobContext) -> IntakeModels:
    models = context.additional_context.get(INTAKE_MODELS)
    if not isinstance(models, IntakeModels):
        raise RuntimeError("the worker runs without intake models")
    return models
