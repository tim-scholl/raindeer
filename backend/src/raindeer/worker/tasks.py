"""Worker tasks. Registered per app instance, so tests can build apps with their own
settings (a Procrastinate Blueprint is mutated when added and can't be shared).

Job arguments and return values are ids and plain flags only, never document text or
personal data: Procrastinate stores them unencrypted and logs them when a job fails.

Tasks that write run commands as the system actor; the worker passes its `CommandServices`
in the job context under `SERVICES`.
"""

from uuid import UUID

import structlog
from procrastinate import App, JobContext, RetryStrategy

from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.domain.ids import new_id

logger = structlog.get_logger(__name__)

HEARTBEAT_TASK = "raindeer.worker.heartbeat"
SERVICES = "command_services"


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
