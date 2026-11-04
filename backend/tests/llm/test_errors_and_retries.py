"""Unavailable models are retried with backoff; rejected requests fail at once (ADR-0013)."""

from collections.abc import Callable

import httpx2
import pytest
from llm_support import (
    CTX,
    TEST_KEY,
    Reply,
    ScriptedGateway,
    SleepRecorder,
    budget_exceeded_response,
    chat_response,
    error_response,
    make_client,
)
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import LlmConfigMissingError, ModelRequestError, ModelUnavailableError
from raindeer.llm.types import Message

SENTINEL = "SENTINEL-c41e-error-text"
MESSAGES = [Message("user", f"TEST: hello {SENTINEL}")]


def _connect_error() -> Exception:
    return httpx2.ConnectError("connection refused")


def _read_timeout() -> Exception:
    return httpx2.ReadTimeout("timed out")


@pytest.mark.parametrize(
    ("make_failure", "reason"),
    [
        (_connect_error, "APIConnectionError"),
        (_read_timeout, "APITimeoutError"),
        (lambda: error_response(500), "status 500"),
        (lambda: error_response(503), "status 503"),
        (lambda: error_response(408), "status 408"),
        (lambda: error_response(429), "status 429"),
        # Other 429s stay transient: only the budget cap's type code is a rejection.
        (lambda: httpx2.Response(429, text="Too Many Requests"), "status 429"),
        (lambda: httpx2.Response(429, json={"error": {"message": "budget"}}), "status 429"),
    ],
)
async def test_unavailable_is_retried_then_raised(
    make_failure: Callable[[], Reply], reason: str
) -> None:
    gateway = ScriptedGateway([make_failure() for _ in range(3)])
    sleep = SleepRecorder()
    async with make_client(gateway, max_retries=2, sleep=sleep) as client:
        with pytest.raises(ModelUnavailableError) as caught:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert len(gateway.requests) == 3
    assert sleep.delays == [0.5, 1.0]
    assert caught.value.attempts == 3
    assert caught.value.reason == reason
    assert caught.value.alias is Alias.EXPLAIN
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


async def test_unavailable_then_answer_succeeds() -> None:
    gateway = ScriptedGateway([error_response(502), _connect_error(), chat_response("Hei!")])
    async with make_client(gateway) as client:
        result = await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
    assert result.text == "Hei!"
    assert result.attempts == 3


async def test_zero_retries_sends_one_request_so_sdk_retries_are_off() -> None:
    gateway = ScriptedGateway([error_response(503)])
    sleep = SleepRecorder()
    async with make_client(gateway, max_retries=0, sleep=sleep) as client:
        with pytest.raises(ModelUnavailableError):
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
    assert len(gateway.requests) == 1
    assert sleep.delays == []


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
async def test_other_4xx_raises_request_error_at_once(status: int) -> None:
    # LiteLLM may echo the request in its error message; it must not reach ours.
    gateway = ScriptedGateway([error_response(status, message=f"bad input {SENTINEL}")])
    sleep = SleepRecorder()
    async with make_client(gateway, sleep=sleep) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert len(gateway.requests) == 1
    assert sleep.delays == []
    error = caught.value
    assert error.status_code == status
    assert SENTINEL not in str(error)
    assert SENTINEL not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None


async def test_a_spent_budget_raises_request_error_at_once() -> None:
    gateway = ScriptedGateway([budget_exceeded_response()])
    sleep = SleepRecorder()
    async with make_client(gateway, sleep=sleep) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert len(gateway.requests) == 1
    assert sleep.delays == []
    error = caught.value
    assert (error.status_code, error.reason, error.attempts) == (429, "budget_exceeded", 1)
    # The gateway's message (its cost figures) stays out of ours.
    assert "Budget has been exceeded" not in str(error)
    assert "Budget has been exceeded" not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None


@pytest.mark.parametrize("status", [400, 503])
async def test_a_budget_error_with_another_status_is_rejected_too(status: int) -> None:
    body = {"error": {"message": "TEST", "type": "budget_exceeded", "code": str(status)}}
    gateway = ScriptedGateway([httpx2.Response(status, json=body)])
    sleep = SleepRecorder()
    async with make_client(gateway, sleep=sleep) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.chat(Alias.EXPLAIN, MESSAGES, CTX)

    assert (caught.value.status_code, caught.value.reason) == (status, "budget_exceeded")
    assert len(gateway.requests) == 1
    assert sleep.delays == []


async def test_requests_go_to_v1_with_the_key() -> None:
    gateway = ScriptedGateway([chat_response("ok")])
    async with make_client(gateway) as client:
        await client.chat(Alias.EXPLAIN, MESSAGES, CTX)
    request = gateway.requests[0]
    assert request.path == "/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {TEST_KEY}"


def test_from_settings_needs_base_url_and_key() -> None:
    # Explicit values, because `just test` loads RAINDEER_LLM_* from infra/compose/.env.
    url = "postgresql://user:pw@localhost/db"
    with pytest.raises(LlmConfigMissingError, match="RAINDEER_LLM_BASE_URL"):
        LlmClient.from_settings(Settings(database_url=url, llm_base_url="", llm_api_key="k"))
    with pytest.raises(LlmConfigMissingError, match="RAINDEER_LLM_API_KEY"):
        LlmClient.from_settings(
            Settings(database_url=url, llm_base_url="http://gw", llm_api_key="")
        )


def test_from_settings_in_replay_mode_needs_the_cassette_directory() -> None:
    # Pytest runs in replay mode (tests/conftest.py): without a transport and the directory, the
    # client would otherwise call the gateway live.
    settings = Settings(
        database_url="postgresql://user:pw@localhost/db",  # type: ignore[arg-type]
        llm_base_url="http://gw",
        llm_api_key=SecretStr("k"),
    )
    with pytest.raises(LlmConfigMissingError, match="RAINDEER_LLM_CASSETTES"):
        LlmClient.from_settings(settings)


async def test_from_settings_builds_a_client() -> None:
    settings = Settings(
        database_url="postgresql://user:pw@localhost/db",
        llm_base_url="http://gateway.test/",
        llm_api_key=SecretStr(TEST_KEY),
    )
    gateway = ScriptedGateway([chat_response("ok")])
    async with LlmClient.from_settings(settings, transport=gateway.transport()) as client:
        await client.chat(Alias.SMALL, MESSAGES, CTX)
    assert gateway.requests[0].path == "/v1/chat/completions"
