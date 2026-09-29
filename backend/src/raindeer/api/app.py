"""FastAPI app factory. `uvicorn --factory raindeer.api.app:create_app` runs it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from raindeer.api import health
from raindeer.config import Settings, get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.log import configure_logging
from raindeer.security.keys import EnvKeyProvider, KeyProvider


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    # Built eagerly so a missing master key stops the API at startup, not on the first request.
    key_provider: KeyProvider = EnvKeyProvider.from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One engine per app instance; tests build apps with their own settings.
        engine = create_engine(settings)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="rAIndeer API", lifespan=lifespan)
    app.state.settings = settings
    app.state.key_provider = key_provider
    app.include_router(health.router)
    return app
