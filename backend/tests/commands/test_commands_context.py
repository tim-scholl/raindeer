"""Actors and the command clock: "today" is a date in Europe/Helsinki."""

from datetime import UTC, date, datetime

import pytest

from raindeer.commands._framework import Actor, CommandContext, SystemClock
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id


def _today(now: datetime) -> date:
    # `today` reads only `now`; the other parts are never touched here.
    ctx = CommandContext(
        actor=Actor.system("test_job"),
        user_id=None,
        key=None,
        session=None,  # type: ignore[arg-type]
        key_provider=None,  # type: ignore[arg-type]
        document_store=None,  # type: ignore[arg-type]
        jobs=None,  # type: ignore[arg-type]
        event_id=new_id(),
        correlation_id=new_id(),
        idempotency_key=new_id(),
        now=now,
        proposing=False,
        nested=None,  # type: ignore[arg-type]
        effects=[],
    )
    return ctx.today


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # 22:30 UTC is already the next day in Helsinki (UTC+3 in summer, UTC+2 in winter).
        (datetime(2026, 9, 29, 22, 30, tzinfo=UTC), date(2026, 9, 30)),
        (datetime(2026, 12, 31, 21, 59, tzinfo=UTC), date(2026, 12, 31)),
        (datetime(2026, 12, 31, 22, 0, tzinfo=UTC), date(2027, 1, 1)),
    ],
)
def test_today_is_the_helsinki_date(now: datetime, expected: date) -> None:
    assert _today(now) == expected


def test_system_clock_is_utc() -> None:
    assert SystemClock().now().utcoffset() is not None


def test_actor_constructors() -> None:
    user_id = new_id()
    assert Actor.user(user_id) == Actor(ActorKind.USER, str(user_id))
    assert Actor.agent("case_agent") == Actor(ActorKind.AGENT, "case_agent")
    assert Actor.system("intake") == Actor(ActorKind.SYSTEM, "intake")


@pytest.mark.parametrize("name", ["Case", "case-agent", "", "1agent"])
def test_agent_names_are_identifiers(name: str) -> None:
    with pytest.raises(ValueError, match="agent name"):
        Actor.agent(name)


def test_system_actor_needs_a_job_name() -> None:
    with pytest.raises(ValueError, match="job name"):
        Actor.system("")
