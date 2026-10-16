"""Structured output: JSON-schema response_format, Pydantic validation, one retry (ADR-0013)."""

import json

import pytest
from llm_support import CTX, ScriptedGateway, chat_response, make_client
from pydantic import BaseModel

from raindeer.llm.aliases import Alias
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message

SENTINEL = "SENTINEL-7f3a-model-text"
MESSAGES = [Message("system", "Extract the rent."), Message("user", "TEST: rent is 650 euros")]


class Rent(BaseModel):
    amount_cents: int
    currency: str


async def test_valid_first_answer_sends_one_request() -> None:
    gateway = ScriptedGateway([chat_response('{"amount_cents": 65000, "currency": "EUR"}')])
    async with make_client(gateway) as client:
        result = await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)

    assert result.output == Rent(amount_cents=65000, currency="EUR")
    assert not result.repaired
    assert result.attempts == 1
    assert result.alias is Alias.EXTRACT
    assert result.model == "test-model"
    assert len(gateway.requests) == 1

    body = gateway.requests[0].body
    assert body["model"] == "raindeer-extract"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "Rent"
    assert body["response_format"]["json_schema"]["schema"] == Rent.model_json_schema()


async def test_invalid_then_valid_retries_once_with_the_validation_errors() -> None:
    gateway = ScriptedGateway(
        [
            chat_response('{"amount_cents": "a lot"}'),
            chat_response('{"amount_cents": 65000, "currency": "EUR"}'),
        ]
    )
    async with make_client(gateway) as client:
        result = await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)

    assert result.output.amount_cents == 65000
    assert result.repaired
    assert result.attempts == 2
    # Usage is summed over both answers.
    assert result.usage is not None
    assert result.usage.prompt_tokens == 22

    first, second = (r.body["messages"] for r in gateway.requests)
    assert second[: len(first)] == first
    assert second[len(first)] == {"role": "assistant", "content": '{"amount_cents": "a lot"}'}
    correction = second[len(first) + 1]
    assert correction["role"] == "user"
    errors = json.loads(correction["content"].split("\n", 1)[1].rsplit("\n", 1)[0])
    assert {(tuple(e["loc"]), e["type"]) for e in errors} == {
        (("amount_cents",), "int_parsing"),
        (("currency",), "missing"),
    }
    # The input values themselves aren't echoed back in the error list.
    assert "a lot" not in correction["content"]


async def test_invalid_json_counts_as_a_validation_failure() -> None:
    gateway = ScriptedGateway(
        [
            chat_response("Sure! Here you go"),
            chat_response('{"amount_cents": 1, "currency": "EUR"}'),
        ]
    )
    async with make_client(gateway) as client:
        result = await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)
    assert result.repaired


async def test_invalid_twice_raises_without_model_text() -> None:
    gateway = ScriptedGateway(
        [
            chat_response(f'{{"amount_cents": "{SENTINEL}"}}'),
            chat_response(f"not json {SENTINEL}"),
        ]
    )
    async with make_client(gateway) as client:
        with pytest.raises(StructuredOutputError) as caught:
            await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)

    error = caught.value
    assert len(gateway.requests) == 2
    assert error.answers == 2
    assert error.error_types == ("json_invalid",)
    assert error.alias is Alias.EXTRACT
    assert SENTINEL not in str(error)
    assert SENTINEL not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None


async def test_empty_content_counts_as_invalid() -> None:
    gateway = ScriptedGateway([chat_response(None), chat_response(None)])
    async with make_client(gateway) as client:
        with pytest.raises(StructuredOutputError):
            await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)


async def test_temperature_is_sent_only_when_given() -> None:
    answer = '{"amount_cents": 65000, "currency": "EUR"}'
    gateway = ScriptedGateway([chat_response(answer), chat_response(answer)])
    async with make_client(gateway) as client:
        await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX)
        await client.structured(Alias.EXTRACT, MESSAGES, Rent, CTX, temperature=0)

    unset, cold = (request.body for request in gateway.requests)
    assert "temperature" not in unset
    assert cold["temperature"] == 0
