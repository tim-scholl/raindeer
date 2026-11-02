"""Chat with tools, embeddings in input order, rerank mapped to input indices (ADR-0013)."""

import httpx2
import pytest
from llm_support import (
    CTX,
    ScriptedGateway,
    SleepRecorder,
    budget_exceeded_response,
    chat_response,
    embedding_response,
    fixture_response,
    make_client,
)
from pydantic import BaseModel

from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelRequestError
from raindeer.llm.types import Message, RerankHit, ToolCall, ToolSpec, Usage


class LookUpDeadline(BaseModel):
    decision_id: str


DEADLINE_TOOL = ToolSpec(
    name="look_up_deadline",
    description="Find the appeal deadline of a decision.",
    parameters=LookUpDeadline,
)


async def test_chat_returns_text_with_metadata() -> None:
    gateway = ScriptedGateway([chat_response("Hei! TEST")])
    async with make_client(gateway) as client:
        result = await client.chat(Alias.EXPLAIN, [Message("user", "TEST: moi")], CTX)

    assert result.text == "Hei! TEST"
    assert result.tool_calls == ()
    assert result.alias is Alias.EXPLAIN
    assert result.model == "test-model"
    assert result.usage == Usage(prompt_tokens=11, completion_tokens=7)
    assert result.attempts == 1
    assert result.latency_seconds >= 0
    body = gateway.requests[0].body
    assert body["model"] == "raindeer-explain"
    assert body["messages"] == [{"role": "user", "content": "TEST: moi"}]
    assert "tools" not in body
    assert "temperature" not in body


async def test_chat_sends_the_temperature_when_given() -> None:
    gateway = ScriptedGateway([chat_response("Hei! TEST")])
    async with make_client(gateway) as client:
        await client.chat(Alias.EXPLAIN, [Message("user", "TEST: moi")], CTX, temperature=0)

    assert gateway.requests[0].body["temperature"] == 0


async def test_chat_reports_why_the_answer_ended() -> None:
    gateway = ScriptedGateway([chat_response("Hei! TEST")])
    async with make_client(gateway) as client:
        result = await client.chat(Alias.EXPLAIN, [Message("user", "TEST: moi")], CTX)

    assert result.finish_reason == "stop"


async def test_chat_reports_an_answer_cut_off_at_the_output_limit() -> None:
    gateway = ScriptedGateway([chat_response("Hei! TE", finish_reason="length")])
    async with make_client(gateway) as client:
        result = await client.chat(Alias.EXPLAIN, [Message("user", "TEST: moi")], CTX)

    assert result.finish_reason == "length"
    assert result.text == "Hei! TE"


async def test_chat_with_tools_returns_typed_tool_calls() -> None:
    gateway = ScriptedGateway(
        [
            chat_response(
                None,
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "look_up_deadline",
                            "arguments": '{"decision_id": "TEST-1"}',
                        },
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {"name": "look_up_deadline", "arguments": "{not json"},
                    },
                ],
            )
        ]
    )
    async with make_client(gateway) as client:
        result = await client.chat(
            Alias.EXPLAIN, [Message("user", "TEST: when?")], CTX, tools=[DEADLINE_TOOL]
        )

    assert result.text is None
    # Arguments stay as the model wrote them, even when they aren't valid JSON.
    assert result.tool_calls == (
        ToolCall(id="call_1", name="look_up_deadline", arguments='{"decision_id": "TEST-1"}'),
        ToolCall(id="call_2", name="look_up_deadline", arguments="{not json"),
    )
    assert gateway.requests[0].body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "look_up_deadline",
                "description": "Find the appeal deadline of a decision.",
                "parameters": LookUpDeadline.model_json_schema(),
            },
        }
    ]


async def test_chat_without_choices_is_a_request_error() -> None:
    response = chat_response("x")
    body = response.json()
    body["choices"] = []
    gateway = ScriptedGateway([httpx2.Response(200, json=body)])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError):
            await client.chat(Alias.EXPLAIN, [Message("user", "TEST")], CTX)


async def test_embed_returns_one_vector_per_input_in_order() -> None:
    gateway = ScriptedGateway([embedding_response({2: [0.0, 2.0], 0: [0.0, 0.5], 1: [1.0, 1.5]})])
    async with make_client(gateway) as client:
        result = await client.embed(Alias.EMBED, ["TEST a", "TEST b", "TEST c"], CTX)

    assert result.vectors == [[0.0, 0.5], [1.0, 1.5], [0.0, 2.0]]
    assert result.model == "test-embed-model"
    assert result.usage == Usage(prompt_tokens=5, completion_tokens=None)
    request = gateway.requests[0]
    assert request.path == "/v1/embeddings"
    assert request.body == {
        "model": "raindeer-embed",
        "input": ["TEST a", "TEST b", "TEST c"],
        "encoding_format": "float",
    }


async def test_embed_with_a_missing_vector_is_a_request_error() -> None:
    gateway = ScriptedGateway([embedding_response({0: [0.1], 2: [0.3]})])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError):
            await client.embed(Alias.EMBED, ["TEST a", "TEST b", "TEST c"], CTX)


async def test_rerank_maps_scores_to_input_indices() -> None:
    documents = [
        "TEST: Tukea maksetaan kuukausittain.",
        "TEST: Sää on tänään pilvinen.",
        "TEST: Asumistuki haetaan Kelasta.",
    ]
    gateway = ScriptedGateway([fixture_response("rerank_response.json")])
    async with make_client(gateway) as client:
        result = await client.rerank(
            Alias.RERANK, "TEST: mistä haen asumistukea?", documents, CTX, top_n=3
        )

    assert result.hits == (
        RerankHit(index=2, score=0.91),
        RerankHit(index=0, score=0.42),
        RerankHit(index=1, score=0.07),
    )
    assert result.alias is Alias.RERANK
    assert result.attempts == 1
    request = gateway.requests[0]
    assert request.path == "/v1/rerank"
    assert request.body == {
        "model": "raindeer-rerank",
        "query": "TEST: mistä haen asumistukea?",
        "documents": documents,
        "top_n": 3,
    }


async def test_embed_on_a_spent_budget_is_a_request_error_without_retries() -> None:
    gateway = ScriptedGateway([budget_exceeded_response()])
    sleep = SleepRecorder()
    async with make_client(gateway, sleep=sleep) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.embed(Alias.EMBED, ["TEST a"], CTX)

    assert (caught.value.reason, caught.value.attempts) == ("budget_exceeded", 1)
    assert len(gateway.requests) == 1
    assert sleep.delays == []


async def test_rerank_on_a_spent_budget_is_a_request_error_without_retries() -> None:
    # Not `ModelUnavailableError`, which the search would take for an outage and fall back.
    gateway = ScriptedGateway([budget_exceeded_response()])
    sleep = SleepRecorder()
    async with make_client(gateway, sleep=sleep) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.rerank(Alias.RERANK, "TEST", ["TEST a", "TEST b"], CTX)

    assert (caught.value.reason, caught.value.attempts) == ("budget_exceeded", 1)
    assert len(gateway.requests) == 1
    assert sleep.delays == []


async def test_rerank_index_out_of_range_is_a_request_error() -> None:
    gateway = ScriptedGateway([fixture_response("rerank_response.json")])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError):
            await client.rerank(Alias.RERANK, "TEST", ["only one", "and two"], CTX)


async def test_rerank_malformed_response_is_a_request_error() -> None:
    gateway = ScriptedGateway([httpx2.Response(200, json={"results": [{"index": "SENTINEL"}]})])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError) as caught:
            await client.rerank(Alias.RERANK, "TEST", ["a"], CTX)
    assert "SENTINEL" not in str(caught.value)
    assert caught.value.__context__ is None


MALFORMED_SENTINEL = "SENTINEL-e88d-malformed"


@pytest.mark.parametrize(
    "response",
    [
        # A base URL pointing at a proxy or login page.
        httpx2.Response(200, text=f"<html>{MALFORMED_SENTINEL}</html>"),
        httpx2.Response(
            200,
            content=f"{{not json {MALFORMED_SENTINEL}",
            headers={"content-type": "application/json"},
        ),
        httpx2.Response(200, json={"id": "x", "model": "m", "choices": [{"index": 0}]}),
    ],
    ids=["html", "invalid-json", "choice-without-message"],
)
@pytest.mark.parametrize("method", ["chat", "structured"])
async def test_malformed_chat_answer_is_a_request_error(
    response: httpx2.Response, method: str
) -> None:
    class Out(BaseModel):
        x: int

    gateway = ScriptedGateway([response])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError) as caught:
            if method == "chat":
                await client.chat(Alias.EXPLAIN, [Message("user", "TEST")], CTX)
            else:
                await client.structured(Alias.EXTRACT, [Message("user", "TEST")], Out, CTX)

    assert len(gateway.requests) == 1
    assert MALFORMED_SENTINEL not in str(caught.value) + repr(caught.value)
    assert caught.value.__context__ is None


async def test_embed_without_usage_reports_none() -> None:
    response = embedding_response({0: [0.1]})
    body = response.json()
    del body["usage"]
    gateway = ScriptedGateway([httpx2.Response(200, json=body)])
    async with make_client(gateway) as client:
        result = await client.embed(Alias.EMBED, ["TEST"], CTX)
    assert result.usage is None
    assert result.vectors == [[0.1]]


async def test_embed_with_a_duplicate_index_is_a_request_error() -> None:
    body = embedding_response({0: [0.1]}).json()
    body["data"].append({"object": "embedding", "index": 0, "embedding": [0.9]})
    gateway = ScriptedGateway([httpx2.Response(200, json=body)])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError):
            await client.embed(Alias.EMBED, ["TEST"], CTX)


async def test_rerank_with_a_duplicate_index_is_a_request_error() -> None:
    body = {"results": [{"index": 0, "relevance_score": 0.5}, {"index": 0, "relevance_score": 0.4}]}
    gateway = ScriptedGateway([httpx2.Response(200, json=body)])
    async with make_client(gateway) as client:
        with pytest.raises(ModelRequestError):
            await client.rerank(Alias.RERANK, "TEST", ["a", "b"], CTX)
