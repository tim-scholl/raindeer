"""Procrastinate app factories. Jobs live in the `raindeer` database (psycopg 3)."""

from procrastinate import App, PsycopgConnector

from raindeer.config import Settings
from raindeer.worker import tasks


def create_queue_app(settings: Settings) -> App:
    """An app without tasks: enough to defer jobs by name (the API)."""
    return App(connector=PsycopgConnector(conninfo=settings.psycopg_conninfo))


def create_worker_app(settings: Settings) -> App:
    app = create_queue_app(settings)
    tasks.register(app)
    return app
