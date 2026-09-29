"""Worker tasks. Registered per app instance, so tests can build apps with their own
settings (a Procrastinate Blueprint is mutated when added and can't be shared).

Job arguments and return values are ids and plain flags only, never document text or
personal data: Procrastinate stores them unencrypted and logs them when a job fails."""

import structlog
from procrastinate import App

logger = structlog.get_logger(__name__)

HEARTBEAT_TASK = "raindeer.worker.heartbeat"


def register(app: App) -> None:
    @app.periodic(cron="* * * * *")
    @app.task(name=HEARTBEAT_TASK, queueing_lock=HEARTBEAT_TASK)
    async def heartbeat(timestamp: int) -> None:
        """Logs once a minute; proves the worker picks up periodic jobs from Postgres."""
        logger.info("worker_heartbeat", scheduled_for=timestamp)
