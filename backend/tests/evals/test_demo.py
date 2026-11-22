"""The showcase demo's readiness check and reset (task 9.4): `just demo`, `just demo-reset`."""

import json
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from raindeer.domain.kinds import Locale
from raindeer.evals.demo import (
    DEMO_USER,
    SEEDED_USERS,
    DemoError,
    SeededUser,
    delete_account_request,
    live_workers,
    main,
    reset_demo,
    wait_ready,
    worker_reason,
)
from raindeer.evals.seed import PersonaError


class _Clock:
    """Monotonic seconds that only the fake sleep moves."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps = 0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.sleeps += 1


def _after(calls: int, reason: str) -> Callable[[], Awaitable[str | None]]:
    """A check that fails with `reason` until its `calls`-th call."""
    count = 0

    async def check() -> str | None:
        nonlocal count
        count += 1
        return None if count >= calls else reason

    return check


async def test_every_check_passing_at_once_is_ready_without_waiting() -> None:
    clock = _Clock()
    failing = await wait_ready(
        {"api": _after(1, "down"), "web": _after(1, "down")},
        timeout=60,
        clock=clock,
        sleep=clock.sleep,
    )
    assert failing == {}
    assert clock.sleeps == 0


async def test_a_check_that_passes_later_is_waited_for() -> None:
    clock = _Clock()
    failing = await wait_ready(
        {"api": _after(1, "down"), "worker": _after(4, "no worker")},
        timeout=60,
        clock=clock,
        sleep=clock.sleep,
    )
    assert failing == {}
    assert clock.sleeps == 3


async def test_a_check_still_failing_at_the_timeout_is_returned_with_its_reason() -> None:
    clock = _Clock()
    failing = await wait_ready(
        {"api": _after(1, "down"), "worker": _after(1000, "no worker")},
        timeout=10,
        interval=2,
        clock=clock,
        sleep=clock.sleep,
    )
    assert failing == {"worker": "no worker"}
    assert clock.now >= 10


def test_one_live_worker_is_ready_and_none_or_two_are_not() -> None:
    assert worker_reason(1) is None
    assert worker_reason(0) == "no worker with a recent heartbeat"
    # A second worker on the queue would take the agents' jobs live, on the real clock.
    reason = worker_reason(2)
    assert reason is not None and "2 workers" in reason


async def test_live_workers_counts_only_recent_heartbeats(db_connection: AsyncConnection) -> None:
    within = timedelta(seconds=30)
    before = await live_workers(db_connection, within)
    await db_connection.execute(
        text(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now()), (now() - interval '5 minutes')"
        )
    )
    assert await live_workers(db_connection, within) == before + 1


def test_the_reset_posts_delete_account_as_the_user() -> None:
    request = delete_account_request("http://127.0.0.1:8100", "a-token")
    assert request.get_method() == "POST"
    assert request.full_url == "http://127.0.0.1:8100/v1/commands/delete_account"
    assert request.get_header("Authorization") == "Bearer a-token"
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("Idempotency-key")
    assert isinstance(request.data, bytes)
    assert json.loads(request.data) == {"confirm": True}


def test_each_reset_has_its_own_idempotency_key() -> None:
    first = delete_account_request("http://127.0.0.1:8100", "t")
    second = delete_account_request("http://127.0.0.1:8100", "t")
    assert first.get_header("Idempotency-key") != second.get_header("Idempotency-key")


@pytest.mark.parametrize("url", ["http://127.0.0.1:8100/", "http://127.0.0.1:8100"])
def test_the_api_url_may_end_in_a_slash(url: str) -> None:
    request = delete_account_request(url, "t")
    assert request.full_url == "http://127.0.0.1:8100/v1/commands/delete_account"


def test_the_demo_seeds_eero_late_anna_as_jari_and_iida_with_her_aid_in_english() -> None:
    assert (
        SeededUser(persona="aleksi", username="eero.testi@example.com", late=True),
        SeededUser(persona="jari", username="anna.testi@example.com", locale=Locale.EN),
        SeededUser(
            persona="iida", username="iida.testi@example.com", locale=Locale.EN, study_aid=True
        ),
    ) == SEEDED_USERS
    assert f"{DEMO_USER}@example.com" not in {u.username for u in SEEDED_USERS}


def test_the_reset_empties_the_new_file_then_seeds_the_others_again() -> None:
    calls: list[tuple[str, str]] = []
    reset_demo(
        delete=lambda user: calls.append(("delete", user)),
        seed=lambda user: calls.append(("seed", user.username)),
    )
    assert calls == [
        ("delete", "aino.testi"),
        ("seed", "eero.testi@example.com"),
        ("seed", "anna.testi@example.com"),
        ("seed", "iida.testi@example.com"),
    ]


def test_a_seed_that_fails_is_a_demo_error() -> None:
    def refuse(user: SeededUser) -> None:
        raise PersonaError("KEYCLOAK_TEST_USER_PASSWORD is not set")

    with pytest.raises(DemoError, match=r"eero\.testi.*KEYCLOAK_TEST_USER_PASSWORD"):
        reset_demo(delete=lambda user: None, seed=refuse)


def test_a_seed_that_finds_the_file_unexpected_is_a_demo_error() -> None:
    def unexpected(user: SeededUser) -> None:
        raise RuntimeError("2 proposed deadlines found for aleksi-yleistuki, not one")

    with pytest.raises(DemoError, match=r"eero\.testi@example\.com: 2 proposed deadlines"):
        reset_demo(delete=lambda user: None, seed=unexpected)


def _recorded_ready(monkeypatch: pytest.MonkeyPatch) -> list[tuple[float, str, str]]:
    calls: list[tuple[float, str, str]] = []

    async def fake_ready(timeout: float, api_url: str, web_url: str) -> None:
        calls.append((timeout, api_url, web_url))

    monkeypatch.setattr("raindeer.evals.demo.ready", fake_ready)
    return calls


def test_ready_checks_the_demo_stack_by_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _recorded_ready(monkeypatch)
    assert main(["ready"]) == 0
    assert calls == [(180.0, "http://127.0.0.1:8100", "http://localhost:3100")]
    assert capsys.readouterr().out == "demo ready: http://localhost:3100\n"


def test_ready_checks_the_stack_at_the_urls_given(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # `just live` (task L.1): the second stack on its own ports.
    calls = _recorded_ready(monkeypatch)
    argv = ["ready", "--api-url", "http://127.0.0.1:8200", "--web-url", "http://localhost:3200"]
    assert main(argv) == 0
    assert calls == [(180.0, "http://127.0.0.1:8200", "http://localhost:3200")]
    assert capsys.readouterr().out == "demo ready: http://localhost:3200\n"


def _recorded_reset(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """The API URL each reset deletes through, with the seed left out."""
    calls: list[tuple[str, str]] = []

    def fake_delete(username: str, api_url: str) -> None:
        calls.append((username, api_url))

    def fake_reset_demo(delete: Callable[[str], None]) -> None:
        delete(DEMO_USER)

    monkeypatch.setattr("raindeer.evals.demo.reset", fake_delete)
    monkeypatch.setattr("raindeer.evals.demo.reset_demo", fake_reset_demo)
    return calls


def test_reset_deletes_through_the_demo_stack_by_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _recorded_reset(monkeypatch)
    assert main(["reset"]) == 0
    assert calls == [("aino.testi", "http://127.0.0.1:8100")]
    assert "open http://localhost:3100 in a new private window" in capsys.readouterr().out


def test_reset_deletes_through_the_stack_at_the_urls_given(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # `just demo-reset` on the live stack (task L.2).
    calls = _recorded_reset(monkeypatch)
    argv = ["reset", "--api-url", "http://127.0.0.1:8200", "--web-url", "http://localhost:3200"]
    assert main(argv) == 0
    assert calls == [("aino.testi", "http://127.0.0.1:8200")]
    assert "open http://localhost:3200 in a new private window" in capsys.readouterr().out
