"""Demo mode (ADR-0027): the fixed clock only with synthetic data, the cassette directory only
in replay mode, and the agents recorded on the demo stack (amendment 2026-11-08): each process to
its own cassette while intake replays. The API's use of the clock is in
tests/queries/test_queries_api.py, the worker's replayed intake in
tests/commands/test_commands_intake_job.py."""

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import httpx2
import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from raindeer.api.app import create_app
from raindeer.commands._framework import FrozenClock, SystemClock, clock_from_settings
from raindeer.config import Settings
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import LlmConfigMissingError, ModelUnavailableError
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.types import CallContext
from raindeer.worker.models import build_worker_models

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


# --- The agents recorded on the demo stack (amendment 2026-11-08) ------------------------

GATEWAY = "http://gateway.test"
CTX = CallContext(prompt_name="test.prompt", prompt_version="1")


def _embedding(vector: list[float]) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "object": "list",
            "data": [{"object": "embedding", "index": 0, "embedding": vector}],
            "model": "test-embed-model",
            "usage": {"prompt_tokens": 5, "total_tokens": 5},
        },
    )


def _demo_settings(tmp_path: Path, mode: str, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": DATABASE_URL,
        # What the API needs to start; nothing here is contacted.
        "master_key": base64.b64encode(bytes(32)).decode(),
        "oidc_issuer": "http://issuer.test/realms/raindeer",
        "s3_endpoint": "http://127.0.0.1:1",
        "s3_access_key": "TEST",
        "s3_secret_key": "TEST",
        "llm_base_url": GATEWAY,
        "llm_api_key": "sk-test-key-not-a-secret",
        "llm_replay_mode": mode,
        "llm_cassettes": tmp_path / "intake",
        "llm_agent_cassettes": tmp_path / "demo",
        # No retries, so a missed request fails at once.
        "llm_max_retries": 0,
        # No egress check: these tests are about where answers come from.
        "llm_external_aliases": frozenset(),
        "synthetic_data_only": True,
        "fixed_now": DEMO_NOW,
    }
    return Settings(**(values | overrides))


def _fake_gateway(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Stands in for the live gateway where tests/conftest.py refuses the network; records the
    inputs of each embedding request it answers."""
    inputs: list[list[str]] = []

    async def answer(transport: object, request: httpx2.Request) -> httpx2.Response:
        inputs.append(httpx2.Response(200, content=await request.aread()).json()["input"])
        return _embedding([0.5, -0.5])

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", answer)
    return inputs


async def _record_intake(tmp_path: Path, text: str) -> list[float]:
    """An intake cassette, as phase 3 recorded them."""
    gateway = httpx2.MockTransport(lambda request: _embedding([0.25, 0.75]))
    transport = ReplayTransport("record", tmp_path / "intake" / "ocr.json", inner=gateway)
    client = LlmClient(
        base_url=GATEWAY,
        api_key=_demo_settings(tmp_path, "replay").llm_api_key,  # type: ignore[arg-type]
        transport=transport,
        external_aliases=frozenset(),
    )
    async with client:
        return (await client.embed(Alias.EMBED, [text], CTX)).vectors[0]


@pytest.mark.parametrize(
    "missing", [{"fixed_now": None}, {"fixed_now": None, "synthetic_data_only": False}]
)
@pytest.mark.parametrize("mode", ["record", "replay"])
def test_the_agent_cassettes_are_refused_without_the_demo_clock(
    tmp_path: Path, mode: str, missing: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError, match="RAINDEER_FIXED_NOW"):
        _demo_settings(tmp_path, mode, **missing)


def test_record_mode_without_synthetic_data_is_refused(tmp_path: Path) -> None:
    # The fixed clock's own check (ADR-0027) stops it first.
    with pytest.raises(ValidationError, match="RAINDEER_SYNTHETIC_DATA_ONLY"):
        _demo_settings(tmp_path, "record", synthetic_data_only=False)


def test_the_agent_cassettes_are_refused_in_live_mode(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="RAINDEER_LLM_REPLAY_MODE"):
        _demo_settings(tmp_path, "live", llm_cassettes=None)


def test_recording_the_agents_needs_the_intake_cassettes(tmp_path: Path) -> None:
    # Otherwise intake would have nothing to replay from, and nothing may send it live.
    with pytest.raises(ValidationError, match="RAINDEER_LLM_CASSETTES"):
        _demo_settings(tmp_path, "record", llm_cassettes=None)


@pytest.mark.parametrize("record_as", [None, "api"])
def test_record_mode_from_settings_outside_the_demo_is_refused(
    tmp_path: Path, record_as: Literal["api"] | None
) -> None:
    # The evals and the smoke suite record through a transport they pass in; a client built from
    # settings alone would otherwise call the gateway live.
    settings = _demo_settings(
        tmp_path,
        "record",
        llm_cassettes=None,
        llm_agent_cassettes=None,
        fixed_now=None,
        synthetic_data_only=False,
    )
    with pytest.raises(LlmConfigMissingError, match="transport passed in"):
        LlmClient.from_settings(settings, record_as=record_as)


def test_the_intake_cassettes_in_record_mode_need_the_agent_cassettes(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="RAINDEER_LLM_AGENT_CASSETTES"):
        _demo_settings(tmp_path, "record", llm_agent_cassettes=None)


async def test_the_api_records_its_agent_calls_and_replays_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _record_intake(tmp_path, "TEST: intake")
    with monkeypatch.context() as gateway:
        sent = _fake_gateway(gateway)
        app = create_app(_demo_settings(tmp_path, "record"))
        async with app.router.lifespan_context(app):
            recorded = await app.state.chat_models.llm.embed(Alias.EMBED, ["TEST: chat"], CTX)

    assert sent == [["TEST: chat"]]
    assert sorted(path.name for path in (tmp_path / "demo").iterdir()) == ["api.json"]

    # The gateway refuses again (tests/conftest.py): replay answers from the directories.
    app = create_app(_demo_settings(tmp_path, "replay"))
    async with app.router.lifespan_context(app):
        replayed = await app.state.chat_models.llm.embed(Alias.EMBED, ["TEST: chat"], CTX)

    assert replayed.vectors == recorded.vectors == [[0.5, -0.5]]


async def test_the_worker_records_the_agents_while_intake_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    intake_vector = await _record_intake(tmp_path, "TEST: intake")
    with monkeypatch.context() as gateway:
        sent = _fake_gateway(gateway)
        models = build_worker_models(_demo_settings(tmp_path, "record"))
        try:
            intake = await models.intake.llm.embed(Alias.EMBED, ["TEST: intake"], CTX)
            explained = await models.explainer.llm.embed(Alias.EMBED, ["TEST: explain"], CTX)
            # An intake request nobody recorded fails as in an outage; it isn't sent live.
            with pytest.raises(ModelUnavailableError):
                await models.intake.llm.embed(Alias.EMBED, ["TEST: not recorded"], CTX)
        finally:
            await models.aclose()

    assert sent == [["TEST: explain"]]
    assert intake.vectors == [intake_vector]
    assert models.explainer.embedder is models.explainer.reranker is models.explainer.llm
    assert sorted(path.name for path in (tmp_path / "demo").iterdir()) == ["worker.json"]

    models = build_worker_models(_demo_settings(tmp_path, "replay"))
    try:
        replayed = await models.explainer.llm.embed(Alias.EMBED, ["TEST: explain"], CTX)
        replayed_intake = await models.intake.llm.embed(Alias.EMBED, ["TEST: intake"], CTX)
    finally:
        await models.aclose()

    assert replayed.vectors == explained.vectors == [[0.5, -0.5]]
    assert replayed_intake.vectors == [intake_vector]
