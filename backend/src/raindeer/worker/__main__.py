"""Worker entry point: `python -m raindeer.worker` (or `just worker`)."""

import asyncio

import structlog

from raindeer.commands._framework import CommandServices
from raindeer.config import get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.log import configure_logging
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.s3 import S3DocumentStore
from raindeer.worker.app import create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.tasks import SERVICES

logger = structlog.get_logger("raindeer.worker")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = create_worker_app(settings)
    # Like the API: a missing master key or storage setting stops the worker at startup.
    key_provider = EnvKeyProvider.from_settings(settings)
    document_store = S3DocumentStore.from_settings(settings)
    engine = create_engine(settings)
    services = CommandServices(
        session_factory=create_session_factory(engine),
        key_provider=key_provider,
        document_store=document_store,
        jobs=ProcrastinateJobQueue(app),
    )
    logger.info("worker_starting", tasks=sorted(app.tasks))
    try:
        # Procrastinate installs SIGINT/SIGTERM handlers and finishes running jobs on shutdown.
        async with app.open_async():
            await app.run_worker_async(additional_context={SERVICES: services})
    finally:
        document_store.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
