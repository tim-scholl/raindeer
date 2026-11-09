"""Worker entry point: `python -m raindeer.worker` (or `just worker`)."""

import asyncio

import structlog

from raindeer.agents.explainer import ExplainerModels
from raindeer.commands._framework import CommandServices, clock_from_settings
from raindeer.config import get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.intake.ocr import ocr_provider_from_settings
from raindeer.intake.pipeline import IntakeModels
from raindeer.llm.client import LlmClient
from raindeer.log import configure_logging
from raindeer.notifications.directory import KeycloakEmailDirectory
from raindeer.notifications.email import SmtpEmailSender
from raindeer.notifications.templates import load_templates
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.s3 import S3DocumentStore
from raindeer.worker.app import create_worker_app
from raindeer.worker.queue import ProcrastinateJobQueue
from raindeer.worker.reminders import ReminderServices
from raindeer.worker.tasks import EXPLAINER_MODELS, INTAKE_MODELS, REMINDER_SERVICES, SERVICES

logger = structlog.get_logger("raindeer.worker")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = create_worker_app(settings)
    # Like the API: a missing master key, storage or gateway setting stops the worker at startup,
    # and so do a missing notifier secret and an invalid reminder template (task 4.9).
    key_provider = EnvKeyProvider.from_settings(settings)
    document_store = S3DocumentStore.from_settings(settings)
    load_templates()
    directory = KeycloakEmailDirectory.from_settings(settings)
    reminders = ReminderServices(
        sender=SmtpEmailSender.from_settings(settings),
        directory=directory,
        app_url=settings.app_url,
    )
    llm = LlmClient.from_settings(settings)
    engine = create_engine(settings)
    services = CommandServices(
        session_factory=create_session_factory(engine),
        key_provider=key_provider,
        document_store=document_store,
        jobs=ProcrastinateJobQueue(app),
        clock=clock_from_settings(settings),
    )
    models = IntakeModels(
        llm=llm,
        ocr=ocr_provider_from_settings(settings, llm),
        image_path=settings.intake_image_path,
    )
    logger.info("worker_starting", tasks=sorted(app.tasks))
    try:
        # Procrastinate installs SIGINT/SIGTERM handlers and finishes running jobs on shutdown.
        async with app.open_async():
            await app.run_worker_async(
                additional_context={
                    SERVICES: services,
                    INTAKE_MODELS: models,
                    REMINDER_SERVICES: reminders,
                    # The explain, draft and verify calls, and the search fallback's embed and
                    # rerank.
                    EXPLAINER_MODELS: ExplainerModels(llm=llm, embedder=llm, reranker=llm),
                }
            )
    finally:
        await llm.aclose()
        await directory.aclose()
        document_store.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
