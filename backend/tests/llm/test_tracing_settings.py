"""Tracing settings (ADR-0014, task 2.5): content tracing only to a local Langfuse; no keys,
no tracing and nothing printed."""

import uuid

import httpx2
import pytest
from llm_support import CTX, ScriptedGateway, chat_response
from pydantic import ValidationError

from raindeer.config import Settings, is_local_langfuse_host
from raindeer.llm import tracing
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import Message

DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"


def _settings() -> Settings:
    return Settings(database_url=DATABASE_URL)  # type: ignore[arg-type]


def _set_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", f"pk-lf-test-{uuid.uuid4().hex}")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test-not-a-secret")


@pytest.mark.parametrize(
    "host",
    [
        "http://localhost:3000",
        "http://LOCALHOST:3000/",
        "https://localhost",
        "http://127.0.0.1:3000",
        "http://127.3.2.1:3000",
        "http://[::1]:3000",
        "http://langfuse-web:3000",
    ],
)
def test_local_hosts(host: str) -> None:
    assert is_local_langfuse_host(host)


@pytest.mark.parametrize(
    "host",
    [
        "https://cloud.langfuse.com",
        "https://us.cloud.langfuse.com",
        "http://192.168.1.20:3000",
        "http://10.0.0.5:3000",
        "http://localhost.example.com:3000",
        "http://127.0.0.1.nip.io:3000",
        "http://langfuse-web.example.org:3000",
        "http://0.0.0.0:3000",
        "localhost:3000",
        "http://[::1",
        "",
    ],
)
def test_non_local_hosts(host: str) -> None:
    assert not is_local_langfuse_host(host)


def test_content_tracing_is_off_by_default() -> None:
    assert _settings().llm_trace_content is False


@pytest.mark.parametrize("host", ["https://cloud.langfuse.com", "http://192.168.1.20:3000"])
def test_content_tracing_refused_with_a_non_local_host(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", host)
    monkeypatch.setenv("RAINDEER_LLM_TRACE_CONTENT", "true")

    with pytest.raises(ValidationError, match="RAINDEER_LLM_TRACE_CONTENT"):
        _settings()


def test_content_tracing_accepted_with_a_local_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:3000")
    monkeypatch.setenv("RAINDEER_LLM_TRACE_CONTENT", "true")

    settings = _settings()

    assert settings.llm_trace_content is True
    assert settings.langfuse_host == "http://localhost:3000"


def test_tracing_without_content_accepts_a_non_local_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", "https://langfuse.example.org/")

    assert _settings().langfuse_host == "https://langfuse.example.org"


@pytest.mark.parametrize(
    "host", ["/", "localhost:3000", "ftp://localhost", "http://", "http://[::1"]
)
def test_host_must_be_an_http_url(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    # The SDK would treat it as unset and fall back to Langfuse Cloud.
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", host)

    with pytest.raises(ValidationError, match="http"):
        _settings()


def test_keys_without_a_host_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # The SDK would fall back to Langfuse Cloud.
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", "")

    with pytest.raises(ValidationError, match="LANGFUSE_HOST"):
        _settings()


@pytest.mark.parametrize("missing", ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
def test_one_key_alone_is_refused(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    _set_keys(monkeypatch)
    monkeypatch.setenv(missing, "")
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:3000")

    with pytest.raises(ValidationError, match="LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY"):
        _settings()


def test_secret_key_is_not_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-SENTINEL-secret")
    monkeypatch.setenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
    monkeypatch.setenv("RAINDEER_LLM_TRACE_CONTENT", "true")

    with pytest.raises(ValidationError) as caught:
        _settings()

    assert "SENTINEL" not in str(caught.value)


async def test_empty_keys_export_nothing_and_print_nothing(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail("a Langfuse client was created without keys")

    monkeypatch.setattr(tracing, "Langfuse", refuse)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "")
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:3000")
    monkeypatch.setenv("RAINDEER_LLM_BASE_URL", "http://gateway.test")
    monkeypatch.setenv("RAINDEER_LLM_API_KEY", "sk-test-key-not-a-secret")
    monkeypatch.setenv("RAINDEER_LLM_RETRY_BACKOFF_SECONDS", "0")
    settings = _settings()
    assert ModelTracer.from_settings(settings).enabled is False

    gateway = ScriptedGateway([httpx2.ConnectError("TEST"), chat_response("TEST")])
    client = LlmClient.from_settings(settings, transport=gateway.transport())
    async with client:
        await client.chat(Alias.EXPLAIN, [Message("user", "TEST")], CTX)

    assert gateway.requests
    out, err = capfd.readouterr()
    assert (out, err) == ("", "")


def test_keys_and_a_host_enable_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:3000")

    tracer = ModelTracer.from_settings(_settings())
    try:
        assert tracer.enabled is True
    finally:
        tracer.shutdown()
