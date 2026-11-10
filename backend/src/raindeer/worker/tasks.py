"""Worker tasks. Registered per app instance, so tests can build apps with their own
settings (a Procrastinate Blueprint is mutated when added and can't be shared).

Job arguments and return values are ids and plain flags only, never document text or
personal data: Procrastinate stores them unencrypted and logs them when a job fails.

Tasks that write run commands as the system actor; the worker passes its `CommandServices`
in the job context under `SERVICES`, what the intake job calls under `INTAKE_MODELS`, the
reminder job's email sender and directory under `REMINDER_SERVICES`, and the agents' models (the
explainer's and the drafter's) under `EXPLAINER_MODELS`.
"""

from typing import Final
from uuid import UUID

import structlog
from procrastinate import App, JobContext, RetryStrategy, builtin_tasks

from raindeer.agents.explainer import ExplainerModels
from raindeer.commands._benefits import RECOMPUTE_JOB, RECOMPUTE_TASK
from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._draft_text import DRAFT_TASK
from raindeer.commands._explanations import EXPLAIN_TASK
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.commands._intake import INTAKE_TASK
from raindeer.domain.ids import new_id
from raindeer.intake.pipeline import IntakeModels
from raindeer.worker.daily import DAILY_TASK, run_daily, scan_past_due
from raindeer.worker.drafts import run_draft_text
from raindeer.worker.explanations import run_explanation
from raindeer.worker.intake import run_intake, sweep
from raindeer.worker.queue import ProcrastinateJobLookup
from raindeer.worker.reminders import (
    SEND_TASK,
    ReminderServices,
    scan_reminders,
    send_reminder,
)

logger = structlog.get_logger(__name__)

HEARTBEAT_TASK = "raindeer.worker.heartbeat"
SWEEP_TASK = "raindeer.worker.sweep_documents"
REMOVE_OLD_JOBS_TASK = "raindeer.worker.remove_old_jobs"
SCAN_TASK = "raindeer.worker.scan_reminders"
DAILY_SCAN_TASK = "raindeer.worker.daily_scan"
SERVICES = "command_services"
INTAKE_MODELS = "intake_models"
REMINDER_SERVICES = "reminder_services"
EXPLAINER_MODELS = "explainer_models"

# Retries after the first run: waits of 3, 9, 27, ... 2187 s, about 55 minutes in all (ADR-0015:
# "about an hour" for an unavailable model). The last run fails the document instead.
INTAKE_RETRIES: Final = 7
INTAKE_RETRY = RetryStrategy(max_attempts=INTAKE_RETRIES, exponential_wait=3)
# A reminder that Keycloak or the mail server can't take is retried every 3 minutes, five times
# (15 minutes, ADR-0019), then waits, still scheduled, for the next scan.
SEND_RETRY = RetryStrategy(max_attempts=5, wait=180)
# The daily scan and job: four retries, waits of 2, 4, 8 and 16 s (about 30 s in all).
DAILY_RETRY = RetryStrategy(max_attempts=4, exponential_wait=2)
# The explainer: four retries, waits of 2, 4, 8 and 16 s (about 30 s in all); the last run
# records the explanation as failed, and the user may ask again (task 7.12).
EXPLAIN_RETRIES: Final = 4
EXPLAIN_RETRY = RetryStrategy(max_attempts=EXPLAIN_RETRIES, exponential_wait=2)
# The drafter, the same way: the last run records the text as failed (task 7.14).
DRAFT_RETRIES: Final = 4
DRAFT_RETRY = RetryStrategy(max_attempts=DRAFT_RETRIES, exponential_wait=2)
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

    # Queued by `request_recomputation` with the user's lock (ADR-0028); retried like the
    # cross-check, and a run that fails for good waits for the next change.
    @app.task(
        name=RECOMPUTE_TASK,
        pass_context=True,
        retry=RetryStrategy(max_attempts=4, exponential_wait=2),
    )
    async def recompute_benefits(context: JobContext, user_id: str) -> None:
        await run_recompute_benefits(_services(context), UUID(user_id))

    @app.task(name=INTAKE_TASK, pass_context=True, retry=INTAKE_RETRY)
    async def intake_document(context: JobContext, document_id: str, user_id: str) -> None:
        await run_intake(
            _services(context),
            _intake_models(context),
            UUID(document_id),
            UUID(user_id),
            last_attempt=is_last_intake_attempt(context.job.attempts),
        )

    # Queued by request_explanation with the explanation's lock (ADR-0024).
    @app.task(name=EXPLAIN_TASK, pass_context=True, retry=EXPLAIN_RETRY)
    async def explain_decision(context: JobContext, explanation_id: str, user_id: str) -> None:
        await run_explanation(
            _services(context),
            _explainer_models(context),
            UUID(explanation_id),
            UUID(user_id),
            last_attempt=is_last_explain_attempt(context.job.attempts),
        )

    # Queued by generate_draft_text with the draft's lock (ADR-0025 amendment 2026-11-02).
    @app.task(name=DRAFT_TASK, pass_context=True, retry=DRAFT_RETRY)
    async def draft_text(context: JobContext, draft_id: str, user_id: str) -> None:
        await run_draft_text(
            _services(context),
            # The drafter's calls go through the same client as the explainer's.
            _explainer_models(context),
            UUID(draft_id),
            UUID(user_id),
            last_attempt=is_last_draft_attempt(context.job.attempts),
        )

    @app.periodic(cron="*/5 * * * *")
    @app.task(name=SWEEP_TASK, queueing_lock=SWEEP_TASK, pass_context=True)
    async def sweep_documents(context: JobContext, timestamp: int) -> None:
        """Queues intake again for documents whose job was lost (ADR-0015)."""
        await sweep(_services(context), ProcrastinateJobLookup(context.app))

    @app.periodic(cron="* * * * *")
    @app.task(name=SCAN_TASK, queueing_lock=SCAN_TASK, pass_context=True)
    async def scan_due_reminders(context: JobContext, timestamp: int) -> None:
        """Queues a send job for each reminder whose time has come (ADR-0019)."""
        await scan_reminders(_services(context), ProcrastinateJobLookup(context.app))

    # Queued by the scan with the notification's lock, for queueing and for running.
    @app.task(name=SEND_TASK, pass_context=True, retry=SEND_RETRY)
    async def send_due_reminder(context: JobContext, notification_id: str, user_id: str) -> None:
        await send_reminder(
            _services(context),
            _reminder_services(context),
            UUID(notification_id),
            UUID(user_id),
        )

    # Procrastinate's cron is in UTC: 00:30 is 02:30 Helsinki in winter, 03:30 in summer, after
    # midnight in Helsinki either way and before the 09:00 reminders.
    # Unlike the minute scans, a lost run would wait a day: retried like the daily job.
    @app.periodic(cron="30 0 * * *")
    @app.task(
        name=DAILY_SCAN_TASK,
        queueing_lock=DAILY_SCAN_TASK,
        pass_context=True,
        retry=DAILY_RETRY,
    )
    async def daily_scan(context: JobContext, timestamp: int) -> None:
        """Queues the daily job for each user with something past its date (ADR-0018)."""
        await scan_past_due(_services(context), ProcrastinateJobLookup(context.app))

    # Queued by the daily scan with the user's lock; a run that fails for good is caught up
    # the next day.
    @app.task(name=DAILY_TASK, pass_context=True, retry=DAILY_RETRY)
    async def daily_for_user(context: JobContext, user_id: str) -> None:
        await run_daily(_services(context), UUID(user_id))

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


def is_last_explain_attempt(attempts: int) -> bool:
    """`attempts` counts the earlier runs; `EXPLAIN_RETRY` retries no more after this one."""
    return attempts >= EXPLAIN_RETRIES


def is_last_draft_attempt(attempts: int) -> bool:
    """`attempts` counts the earlier runs; `DRAFT_RETRY` retries no more after this one."""
    return attempts >= DRAFT_RETRIES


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


async def run_recompute_benefits(services: CommandServices, user_id: UUID) -> None:
    """Recompute one user's benefits; a user deleted since is skipped. A new idempotency key
    per run, as for the cross-check: each run reads the case file as it is then."""
    try:
        await dispatch(
            services,
            "recompute_benefits",
            {},
            actor=Actor.system(RECOMPUTE_JOB),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    except ObjectNotFoundError:
        logger.info("recompute_benefits_user_gone", user_id=str(user_id))


def _services(context: JobContext) -> CommandServices:
    services = context.additional_context.get(SERVICES)
    if not isinstance(services, CommandServices):
        raise RuntimeError("the worker runs without command services")
    return services


def _reminder_services(context: JobContext) -> ReminderServices:
    services = context.additional_context.get(REMINDER_SERVICES)
    if not isinstance(services, ReminderServices):
        raise RuntimeError("the worker runs without reminder services")
    return services


def _intake_models(context: JobContext) -> IntakeModels:
    models = context.additional_context.get(INTAKE_MODELS)
    if not isinstance(models, IntakeModels):
        raise RuntimeError("the worker runs without intake models")
    return models


def _explainer_models(context: JobContext) -> ExplainerModels:
    models = context.additional_context.get(EXPLAINER_MODELS)
    if not isinstance(models, ExplainerModels):
        raise RuntimeError("the worker runs without explainer models")
    return models
