"""FastAPI app factory. `uvicorn --factory raindeer.api.app:create_app` runs it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from raindeer.api import chat, commands, corpus, drafts, health, queries, uploads
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, NotImplementedYetError
from raindeer.config import Settings, get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.log import configure_logging
from raindeer.queries.catalog import load_catalog
from raindeer.security.auth import TokenValidator
from raindeer.security.keys import EnvKeyProvider, KeyProvider
from raindeer.storage.s3 import S3DocumentStore
from raindeer.worker.app import create_queue_app
from raindeer.worker.queue import ProcrastinateJobQueue


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    # Built eagerly so a missing master key or issuer, or a broken catalog spec, stops the API
    # at startup, not on the first request.
    key_provider: KeyProvider = EnvKeyProvider.from_settings(settings)
    token_validator = TokenValidator.from_settings(settings)
    catalog = load_catalog()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One engine per app instance; tests build apps with their own settings.
        engine = create_engine(settings)
        # Here, not eagerly: `just openapi` and the tests build apps without S3 settings. A
        # missing setting still stops the API at startup.
        document_store = S3DocumentStore.from_settings(settings)
        jobs = ProcrastinateJobQueue(create_queue_app(settings), open_lazily=True)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.command_services = CommandServices(
            session_factory=app.state.session_factory,
            key_provider=key_provider,
            document_store=document_store,
            jobs=jobs,
        )
        try:
            yield
        finally:
            await jobs.close()
            document_store.close()
            await engine.dispose()

    app = FastAPI(title="rAIndeer API", lifespan=lifespan)
    app.state.settings = settings
    app.state.key_provider = key_provider
    app.state.token_validator = token_validator
    app.state.catalog = catalog
    app.add_exception_handler(RequestValidationError, commands.request_validation_error)
    app.add_exception_handler(NotImplementedYetError, commands.command_error)
    app.include_router(health.router)
    app.include_router(commands.build_router(registry))
    app.include_router(queries.router)
    app.include_router(drafts.router)
    app.include_router(chat.router)
    app.include_router(corpus.router)
    app.include_router(uploads.router)
    return app
