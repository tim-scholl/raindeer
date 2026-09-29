"""The worker app registers the heartbeat as a periodic task."""

from raindeer.config import Settings
from raindeer.worker.app import create_worker_app
from raindeer.worker.tasks import HEARTBEAT_TASK

# Building the app doesn't connect; the pool opens in `open_async`.
SETTINGS = Settings(database_url="postgresql://raindeer:unused@127.0.0.1:1/raindeer")


def test_heartbeat_is_registered_as_periodic() -> None:
    app = create_worker_app(SETTINGS)

    assert HEARTBEAT_TASK in app.tasks
    periodic = list(app.periodic_registry.periodic_tasks.values())
    assert [(p.task.name, p.cron) for p in periodic] == [(HEARTBEAT_TASK, "* * * * *")]


def test_each_app_gets_its_own_tasks() -> None:
    first = create_worker_app(SETTINGS)
    second = create_worker_app(SETTINGS)

    assert first.tasks[HEARTBEAT_TASK] is not second.tasks[HEARTBEAT_TASK]
