"""Worker entry point: `python -m raindeer.worker` (or `just worker`)."""

import asyncio

import structlog

from raindeer.config import get_settings
from raindeer.log import configure_logging
from raindeer.worker.app import create_worker_app

logger = structlog.get_logger("raindeer.worker")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = create_worker_app(settings)
    logger.info("worker_starting", tasks=sorted(app.tasks))
    # Procrastinate installs SIGINT/SIGTERM handlers and finishes running jobs on shutdown.
    async with app.open_async():
        await app.run_worker_async()


if __name__ == "__main__":
    asyncio.run(main())
