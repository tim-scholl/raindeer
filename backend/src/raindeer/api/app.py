"""FastAPI app factory. `uvicorn --factory raindeer.api.app:create_app` runs it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from raindeer.agents.chat import ChatModels
from raindeer.api import chat, commands, corpus, drafts, health, queries, uploads
from raindeer.commands import registry
from raindeer.commands._framework import (
    CommandServices,
    NotImplementedYetError,
    clock_from_settings,
)
from raindeer.config import Settings, get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.llm.client import LlmClient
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
    clock = clock_from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One engine per app instance; tests build apps with their own settings.
        engine = create_engine(settings)
        # Here, not eagerly: `just openapi` and the tests build apps without S3 settings. A
        # missing setting still stops the API at startup.
        document_store = S3DocumentStore.from_settings(settings)
        jobs = ProcrastinateJobQueue(create_queue_app(settings), open_lazily=True)
        # Chat turns run in the API (task 7.13): the gateway settings are needed at startup, as
        # in the worker; demo mode replays from its cassettes, or records the chat's calls to
        # `api.json` (ADR-0027).
        llm = LlmClient.from_settings(settings, record_as="api")
        app.state.chat_models = ChatModels(llm=llm, embedder=llm, reranker=llm)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.command_services = CommandServices(
            session_factory=app.state.session_factory,
            key_provider=key_provider,
            document_store=document_store,
            jobs=jobs,
            clock=clock,
        )
        try:
            yield
        finally:
            await chat.finish_running_turns(chat.SHUTDOWN_GRACE_SECONDS)
            await llm.aclose()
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

    def openapi() -> dict[str, Any]:
        if not app.openapi_schema:
            schema = FastAPI.openapi(app)
            # FastAPI cached the raw schema; a failed rename must not leave it served.
            app.openapi_schema = None
            app.openapi_schema = readable_component_names(schema)
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app


_REF = "#/components/schemas/"


def readable_component_names(schema: dict[str, Any]) -> dict[str, Any]:
    """`Sourced_date_` → `SourcedDate`, `Money-Output` → `Money`, `Money-Input` → `MoneyInput`,
    refs included: the generated client's types are named after them (task 8.1).

    The input and output schemas stay apart because responses mark defaulted fields required
    (`DomainModel`). Only the document changes; request validation doesn't read it.
    """
    components = schema["components"]["schemas"]
    renames: dict[str, str] = {}
    for name in components:
        new = name.removesuffix("-Output")
        if new.endswith("-Input"):
            new = new.removesuffix("-Input") + "Input"
        new = "".join(part[:1].upper() + part[1:] for part in new.split("_"))
        if new != name:
            renames[name] = new
    kept = components.keys() - renames.keys()
    targets = list(renames.values())
    clashes = sorted({n for n in targets if n in kept or targets.count(n) > 1})
    if clashes:
        raise ValueError(f"component names would clash: {clashes}")
    refs = {_REF + old: _REF + new for old, new in renames.items()}

    # Refs sit under `$ref` and in discriminator mappings.
    def rewrite(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: rewrite(v) for k, v in node.items()}
        if isinstance(node, list):
            return [rewrite(item) for item in node]
        return refs.get(node, node) if isinstance(node, str) else node

    renamed = rewrite(schema)
    renamed["components"]["schemas"] = dict(
        sorted(
            (renames.get(name, name), body)
            for name, body in renamed["components"]["schemas"].items()
        )
    )
    return renamed
