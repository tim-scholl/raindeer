"""Demo mode's settings (ADR-0024): the fixed clock only with synthetic data, the cassette
directory only in replay mode. The API's use of the clock is in tests/queries/test_queries_api.py,
the worker's replayed intake in tests/commands/test_commands_intake_job.py."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from raindeer.commands._framework import FrozenClock, SystemClock, clock_from_settings
from raindeer.config import Settings

DATABASE_URL = "postgresql://user@localhost/raindeer_test"
DEMO_NOW = datetime(2026, 10, 5, 9, tzinfo=timezone(timedelta(hours=3)))


def test_the_fixed_clock_is_refused_without_synthetic_data() -> None:
    # Settings is what the API and the worker read first, so both refuse to start.
    with pytest.raises(ValidationError, match="RAINDEER_SYNTHETIC_DATA_ONLY"):
        Settings(database_url=DATABASE_URL, fixed_now=DEMO_NOW)  # type: ignore[arg-type]


def test_the_fixed_clock_must_carry_a_timezone() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url=DATABASE_URL,  # type: ignore[arg-type]
            synthetic_data_only=True,
            fixed_now="2026-10-05T09:00",  # type: ignore[arg-type]
        )


def test_with_synthetic_data_the_clock_is_frozen_and_a_warning_logged() -> None:
    settings = Settings(
        database_url=DATABASE_URL,  # type: ignore[arg-type]
        synthetic_data_only=True,
        fixed_now="2026-10-05T09:00+03:00",  # type: ignore[arg-type]
    )
    with capture_logs() as logs:
        clock = clock_from_settings(settings)

    assert clock == FrozenClock(DEMO_NOW)
    assert clock.now() == clock.now() == DEMO_NOW
    assert [(log["event"], log["log_level"]) for log in logs] == [("fixed_clock", "warning")]


def test_without_a_fixed_clock_the_system_clock_and_no_warning() -> None:
    with capture_logs() as logs:
        clock = clock_from_settings(Settings(database_url=DATABASE_URL))  # type: ignore[arg-type]

    assert isinstance(clock, SystemClock)
    assert logs == []


def test_an_empty_value_means_not_set() -> None:
    # As `.env.example` writes them.
    settings = Settings(
        database_url=DATABASE_URL,  # type: ignore[arg-type]
        fixed_now="",  # type: ignore[arg-type]
        llm_cassettes="",  # type: ignore[arg-type]
    )
    assert (settings.fixed_now, settings.llm_cassettes) == (None, None)


def test_the_cassette_directory_needs_replay_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_LLM_REPLAY_MODE", "live")
    with pytest.raises(ValidationError, match="RAINDEER_LLM_REPLAY_MODE=replay"):
        Settings(database_url=DATABASE_URL, llm_cassettes=Path("cassettes"))  # type: ignore[arg-type]
