"""Procrastinate app factory. Jobs live in the `raindeer` database (psycopg 3)."""

from procrastinate import App, PsycopgConnector

from raindeer.config import Settings
from raindeer.worker import tasks


def create_worker_app(settings: Settings) -> App:
    connector = PsycopgConnector(conninfo=settings.psycopg_conninfo)
    app = App(connector=connector)
    tasks.register(app)
    return app
