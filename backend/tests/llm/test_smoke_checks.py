"""Smoke checks and the runner (task 2.7) on scripted gateway fakes: pass, fail and error."""

import base64
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest
from llm_support import (
    ScriptedGateway,
    SleepRecorder,
    chat_response,
    embedding_response,
    error_response,
    make_client,
)
from pydantic import SecretStr

from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.smoke.runner import CaseResult, Outcome, exit_code, run_case, run_suite
from raindeer.llm.smoke.suite import AliasSuite, Check, Level, load_suite

SUITE = load_suite()
CODE = SUITE.page.code
NEEDLE = SUITE.inputs.needle_code

DECISION = {
    "benefit": "asumistuki",
    "monthly_amount_eur": 312.4,
    "period": {"start": "2026-10-01", "end": "2027-09-30"},
    "household_size": 1,
    "appeal_days": 30,
}
FINNISH_TEXT = (
    "Sinulle on myönnetty asumistukea 312,40 euroa kuukaudessa. Tuki maksetaan ajalle "
    "1.10.2026-30.9.2027. Jos et ole tyytyväinen päätökseen, voit hakea siihen muutosta "
    "30 päivän kuluessa siitä, kun olet saanut päätöksen tiedoksi."
)
ENGLISH_TEXT = (
    "You have been granted a housing allowance of 312.40 euros per month for the period. "
    "If you are not happy with the decision, you can appeal it within 30 days."
)


async def _run(alias: Alias, check: Check, gateway: ScriptedGateway) -> CaseResult:
    entry = SUITE.aliases[alias]
    level = dict(entry.cases())[check]
    return await run_case(SUITE, entry, check, level, lambda _e, _c: make_client(gateway))


def _tool_call(name: str, arguments: str, call_id: str = "call_1") -> dict[str, Any]:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def _vector(seed: int, size: int = 1024) -> list[float]:
    return [math.sin(seed * 1000 + i) for i in range(size)]


def _ocr_response(markdown: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "object": "ocr",
            "model": "test-ocr",
            "pages": [{"index": 0, "markdown": markdown}],
            "usage_info": {"pages_processed": 1},
        },
    )


# JSON schema


async def test_json_schema_valid_first_answer_passes() -> None:
    gateway = ScriptedGateway([chat_response(json.dumps(DECISION))])
    result = await _run(Alias.EXTRACT, Check.JSON_SCHEMA, gateway)
    assert (result.outcome, result.level) == ("pass", "required")
    assert "first answer" in result.reason
    assert (result.attempts, result.retries) == (1, 0)
    assert gateway.requests[0].body["response_format"]["type"] == "json_schema"
    assert CODE in gateway.requests[0].body["messages"][1]["content"]


async def test_json_schema_valid_after_the_retry_passes_and_says_so() -> None:
    gateway = ScriptedGateway(
        [chat_response('{"benefit": 1}'), chat_response(json.dumps(DECISION))]
    )
    result = await _run(Alias.SMALL, Check.JSON_SCHEMA, gateway)
    assert result.outcome == "pass"
    assert "after the retry" in result.reason
    assert (result.attempts, result.retries) == (2, 0)


async def test_json_schema_invalid_twice_is_a_wrong_answer_not_an_error() -> None:
    gateway = ScriptedGateway([chat_response("not json"), chat_response('{"benefit": 1}')])
    result = await _run(Alias.VERIFY, Check.JSON_SCHEMA, gateway)
    assert result.outcome == "fail"
    assert result.error_class is None
    assert "after the retry" in result.reason


# Tool calling


VALID_ARGS = '{"decision_date": "2026-09-15", "appeal_days": 30}'


async def test_tool_call_one_valid_call_passes() -> None:
    gateway = ScriptedGateway(
        [chat_response(None, tool_calls=[_tool_call("record_appeal_facts", VALID_ARGS)])]
    )
    result = await _run(Alias.EXPLAIN, Check.TOOL_CALL, gateway)
    assert result.outcome == "pass"
    tools = gateway.requests[0].body["tools"]
    assert [t["function"]["name"] for t in tools] == ["record_appeal_facts"]


@pytest.mark.parametrize(
    ("tool_calls", "reason"),
    [
        (None, "0 tool calls"),
        (
            [
                _tool_call("record_appeal_facts", VALID_ARGS),
                _tool_call("record_appeal_facts", VALID_ARGS, "call_2"),
            ],
            "2 tool calls",
        ),
        ([_tool_call("something_else", VALID_ARGS)], "something_else"),
        ([_tool_call("record_appeal_facts", '{"appeal_days": "thirty"}')], "schema"),
    ],
)
async def test_tool_call_without_exactly_one_valid_call_fails(
    tool_calls: list[dict[str, Any]] | None, reason: str
) -> None:
    gateway = ScriptedGateway([chat_response("Teksti.", tool_calls=tool_calls)])
    result = await _run(Alias.EXPLAIN, Check.TOOL_CALL, gateway)
    assert result.outcome == "fail"
    assert reason in result.reason


# Finnish


async def test_finnish_answer_passes_and_keeps_the_output_for_rating() -> None:
    gateway = ScriptedGateway([chat_response(FINNISH_TEXT)])
    result = await _run(Alias.DRAFT, Check.FINNISH, gateway)
    assert result.outcome == "pass"
    assert result.output == FINNISH_TEXT


async def test_english_answer_fails_the_finnish_check() -> None:
    gateway = ScriptedGateway([chat_response(ENGLISH_TEXT)])
    result = await _run(Alias.EXPLAIN, Check.FINNISH, gateway)
    assert result.outcome == "fail"
    assert result.output == ENGLISH_TEXT


# Long context


async def test_long_context_fills_about_the_configured_share_with_the_needle_early() -> None:
    gateway = ScriptedGateway([chat_response(f"Koodi on {NEEDLE}.")])
    result = await _run(Alias.SMALL, Check.LONG_CONTEXT, gateway)
    assert result.outcome == "pass"
    user = gateway.requests[0].body["messages"][1]["content"]
    context = SUITE.aliases[Alias.SMALL].context
    assert context is not None
    target = context * SUITE.long_context.fill * SUITE.long_context.chars_per_token
    assert 0.97 * target <= len(user) <= 1.03 * target
    assert user.count(NEEDLE) == 1
    assert 0.05 < user.index(NEEDLE) / len(user) < 0.15


async def test_long_context_reports_the_prompt_tokens_against_the_context() -> None:
    gateway = ScriptedGateway([chat_response(NEEDLE)])
    result = await _run(Alias.EXTRACT, Check.LONG_CONTEXT, gateway)
    assert "11 prompt tokens of 32768" in result.reason


@pytest.mark.parametrize(("prompt_tokens", "flagged"), [(31130, True), (31129, False)])
async def test_long_context_flags_a_prompt_that_likely_overflowed(
    prompt_tokens: int, flagged: bool
) -> None:
    response = chat_response("En löydä koodia.")
    answer = response.json()
    answer["usage"]["prompt_tokens"] = prompt_tokens
    gateway = ScriptedGateway([httpx2.Response(200, json=answer)])
    result = await _run(Alias.EXTRACT, Check.LONG_CONTEXT, gateway)
    assert result.outcome == "fail"
    assert ("likely overflowed" in result.reason) is flagged


async def test_long_context_without_the_needle_in_the_answer_fails() -> None:
    gateway = ScriptedGateway([chat_response("En löydä koodia.")])
    result = await _run(Alias.EXTRACT, Check.LONG_CONTEXT, gateway)
    assert result.outcome == "fail"
    assert result.output == "En löydä koodia."


# Vision


async def test_vision_reads_the_code_from_the_page_image() -> None:
    gateway = ScriptedGateway([chat_response(f" {CODE.lower()} ")])
    result = await _run(Alias.VISION, Check.VISION_CODE, gateway)
    assert result.outcome == "pass"
    parts = gateway.requests[0].body["messages"][1]["content"]
    assert [p["type"] for p in parts] == ["text", "image_url"]
    url = parts[1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == SUITE.page.png


async def test_vision_with_a_wrong_code_fails() -> None:
    gateway = ScriptedGateway([chat_response("TEST-AAAA-BBBB")])
    result = await _run(Alias.VISION, Check.VISION_CODE, gateway)
    assert result.outcome == "fail"


# Embeddings


async def test_embed_dimension_matches_the_configured_one() -> None:
    gateway = ScriptedGateway([embedding_response({0: _vector(1)})])
    assert (await _run(Alias.EMBED, Check.EMBED_DIMENSION, gateway)).outcome == "pass"
    gateway = ScriptedGateway([embedding_response({0: _vector(1, 768)})])
    result = await _run(Alias.EMBED, Check.EMBED_DIMENSION, gateway)
    assert result.outcome == "fail"
    assert "768" in result.reason


async def test_embed_same_input_twice_gives_the_same_vector() -> None:
    gateway = ScriptedGateway(
        [embedding_response({0: _vector(1)}), embedding_response({0: _vector(1)})]
    )
    result = await _run(Alias.EMBED, Check.EMBED_SAME_VECTOR, gateway)
    assert result.outcome == "pass"
    assert len(gateway.requests) == 2
    assert gateway.requests[0].body == gateway.requests[1].body


async def test_embed_different_vectors_for_the_same_input_fail() -> None:
    changed = _vector(1)
    changed[5] += 0.01
    gateway = ScriptedGateway(
        [embedding_response({0: _vector(1)}), embedding_response({0: changed})]
    )
    result = await _run(Alias.EMBED, Check.EMBED_SAME_VECTOR, gateway)
    assert result.outcome == "fail"


async def test_embed_paraphrase_must_score_closer_than_the_unrelated_sentence() -> None:
    anchor, near, far = _vector(1), [v + 0.1 for v in _vector(1)], _vector(2)
    gateway = ScriptedGateway([embedding_response({0: anchor, 1: near, 2: far})])
    result = await _run(Alias.EMBED, Check.EMBED_PARAPHRASE, gateway)
    assert result.outcome == "pass"
    assert gateway.requests[0].body["input"] == [
        SUITE.inputs.embed_anchor,
        SUITE.inputs.embed_paraphrase,
        SUITE.inputs.embed_unrelated,
    ]
    gateway = ScriptedGateway([embedding_response({0: anchor, 1: far, 2: near})])
    assert (await _run(Alias.EMBED, Check.EMBED_PARAPHRASE, gateway)).outcome == "fail"


# OCR


async def test_ocr_of_the_page_image_returns_its_text_and_code() -> None:
    gateway = ScriptedGateway([_ocr_response(SUITE.page.text)])
    result = await _run(Alias.OCR, Check.OCR_IMAGE, gateway)
    assert result.outcome == "pass"
    assert gateway.requests[0].body["document"]["type"] == "image_url"


async def test_ocr_of_the_pdf_is_informational() -> None:
    gateway = ScriptedGateway([_ocr_response(SUITE.page.text)])
    result = await _run(Alias.OCR, Check.OCR_PDF, gateway)
    assert (result.outcome, result.level) == ("pass", "informational")
    url = gateway.requests[0].body["document"]["document_url"]
    assert url.startswith("data:application/pdf;base64,")


@pytest.mark.parametrize(
    "markdown",
    [
        SUITE.page.text.replace(CODE, "TEST-AAAA-BBBB"),
        "\n".join(SUITE.page.text.splitlines()[:6]) + f"\n{CODE}",
    ],
    ids=["wrong code", "most text missing"],
)
async def test_ocr_without_the_code_or_most_of_the_text_fails(markdown: str) -> None:
    gateway = ScriptedGateway([_ocr_response(markdown)])
    result = await _run(Alias.OCR, Check.OCR_IMAGE, gateway)
    assert result.outcome == "fail"


# Rerank


def _rerank_response(scores: dict[int, float]) -> httpx2.Response:
    results = [{"index": index, "relevance_score": score} for index, score in scores.items()]
    return httpx2.Response(200, json={"id": "rerank-test", "results": results})


async def test_rerank_finnish_passes_with_the_relevant_passage_first() -> None:
    case = SUITE.inputs.rerank_finnish
    scores = {i: 0.9 if i == case.relevant else 0.1 for i in range(len(case.passages))}
    gateway = ScriptedGateway([_rerank_response(scores)])
    result = await _run(Alias.RERANK, Check.RERANK_FINNISH, gateway)
    assert (result.outcome, result.level) == ("pass", "required")
    assert gateway.requests[0].path == "/v1/rerank"
    assert gateway.requests[0].body == {
        "model": "raindeer-rerank",
        "query": case.query,
        "documents": list(case.passages),
    }


async def test_rerank_with_another_passage_first_fails() -> None:
    case = SUITE.inputs.rerank_finnish
    scores = {i: 0.1 if i == case.relevant else 0.5 + i / 10 for i in range(len(case.passages))}
    result = await _run(
        Alias.RERANK, Check.RERANK_FINNISH, ScriptedGateway([_rerank_response(scores)])
    )
    assert result.outcome == "fail"
    assert f"expected {case.relevant} first" in result.reason


async def test_rerank_swedish_asks_for_the_top_two_and_needs_exactly_two_back() -> None:
    case = SUITE.inputs.rerank_swedish
    other = next(i for i in range(len(case.passages)) if i != case.relevant)
    gateway = ScriptedGateway([_rerank_response({case.relevant: 0.9, other: 0.2})])
    result = await _run(Alias.RERANK, Check.RERANK_SWEDISH, gateway)
    assert result.outcome == "pass"
    assert gateway.requests[0].body["top_n"] == 2
    every = {i: 0.9 if i == case.relevant else 0.1 for i in range(len(case.passages))}
    result = await _run(
        Alias.RERANK, Check.RERANK_SWEDISH, ScriptedGateway([_rerank_response(every)])
    )
    assert result.outcome == "fail"
    assert "3 hit(s), expected 2" in result.reason


# Errors and the runner


async def test_an_unavailable_model_is_an_error_with_its_attempts() -> None:
    gateway = ScriptedGateway([error_response(503)] * 3)
    result = await _run(Alias.EXPLAIN, Check.FINNISH, gateway)
    assert (result.outcome, result.error_class) == ("error", "ModelUnavailableError")
    assert (result.attempts, result.retries) == (3, 2)


async def test_a_rejected_request_is_an_error_not_a_wrong_answer() -> None:
    gateway = ScriptedGateway([error_response(400)])
    result = await _run(Alias.EMBED, Check.EMBED_DIMENSION, gateway)
    assert (result.outcome, result.error_class) == ("error", "ModelRequestError")


async def test_an_unreachable_gateway_makes_every_case_an_error_and_the_run_fail() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    results = await run_suite(SUITE, lambda _e, _c: _client_on(httpx2.MockTransport(refuse)))
    assert len(results) == sum(len(e.cases()) for e in SUITE.aliases.values())
    assert {r.outcome for r in results} == {"error"}
    assert {r.error_class for r in results} == {"ModelUnavailableError"}
    assert exit_code(results) == 1


async def test_run_suite_can_be_limited_to_some_aliases() -> None:
    def factory(_entry: AliasSuite, _check: Check) -> LlmClient:
        raise AssertionError("no case should run")

    # Since task 5.5 no alias is skipped in the real suite, so skip one here.
    entry = replace(SUITE.aliases[Alias.RERANK], required=(), skip="not mapped")
    suite = replace(SUITE, aliases=SUITE.aliases | {Alias.RERANK: entry})
    results = await run_suite(suite, factory, aliases=[Alias.RERANK])
    assert [(r.alias, r.outcome, r.reason) for r in results] == [
        (Alias.RERANK, "skip", "not mapped")
    ]


def _result(outcome: Outcome, level: Level | None) -> CaseResult:
    return CaseResult(
        alias=Alias.EXTRACT,
        check=Check.JSON_SCHEMA,
        level=level,
        outcome=outcome,
        reason="r",
        latency_seconds=0.1,
        attempts=1,
        retries=0,
        error_class=None,
        model=None,
        output=None,
    )


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([("pass", "required"), ("skip", None)], 0),
        ([("pass", "required"), ("fail", "informational"), ("error", "informational")], 0),
        ([("fail", "required")], 1),
        ([("error", "required")], 1),
    ],
)
def test_exit_code_fails_only_on_a_required_check(
    rows: list[tuple[Outcome, Level | None]], code: int
) -> None:
    assert exit_code([_result(outcome, level) for outcome, level in rows]) == code


def _hosted_cases() -> list[tuple[Alias, Check, list[httpx2.Response]]]:
    rerank = SUITE.inputs.rerank_finnish
    scores = {i: 0.9 if i == rerank.relevant else 0.1 for i in range(len(rerank.passages))}
    anchor, near, far = _vector(1), [v + 0.1 for v in _vector(1)], _vector(2)
    return [
        (Alias.EXTRACT, Check.JSON_SCHEMA, [chat_response(json.dumps(DECISION))]),
        (
            Alias.EXPLAIN,
            Check.TOOL_CALL,
            [chat_response(None, tool_calls=[_tool_call("record_appeal_facts", VALID_ARGS)])],
        ),
        (Alias.DRAFT, Check.FINNISH, [chat_response(FINNISH_TEXT)]),
        (Alias.SMALL, Check.LONG_CONTEXT, [chat_response(f"Koodi on {NEEDLE}.")]),
        (Alias.VISION, Check.VISION_CODE, [chat_response(CODE)]),
        (Alias.EMBED, Check.EMBED_PARAPHRASE, [embedding_response({0: anchor, 1: near, 2: far})]),
        (Alias.RERANK, Check.RERANK_FINNISH, [_rerank_response(scores)]),
    ]


@pytest.mark.parametrize(
    ("alias", "check", "replies"), _hosted_cases(), ids=lambda value: str(value)
)
async def test_the_checks_pass_the_egress_guard_on_a_hosted_mapping(
    alias: Alias, check: Check, replies: list[httpx2.Response]
) -> None:
    # Every alias hosted, in synthetic mode (ADR-0022): the suite's committed TEST inputs go out
    # as public text, unredacted, so the checks test the model and not the redaction.
    gateway = ScriptedGateway(list(replies))
    entry = SUITE.aliases[alias]
    level = dict(entry.cases())[check]
    result = await run_case(
        SUITE,
        entry,
        check,
        level,
        lambda _e, _c: make_client(
            gateway, external_aliases=DEFAULT_EXTERNAL_ALIASES, synthetic_data_only=True
        ),
    )
    assert (result.outcome, result.error_class) == ("pass", None)
    assert len(gateway.requests) == 1


async def test_a_missing_cassette_is_not_reported_as_a_row_but_fails_with_the_hint(
    tmp_path: Path,
) -> None:
    transport = ReplayTransport(
        "replay",
        tmp_path / "missing.json",
        rerecord_hint="just smoke-models --record --alias extract",
    )
    entry = SUITE.aliases[Alias.EXTRACT]
    with pytest.raises(CassetteMissError, match="just smoke-models --record --alias extract"):
        await run_case(
            SUITE, entry, Check.JSON_SCHEMA, "required", lambda _e, _c: _client_on(transport)
        )


def _client_on(transport: httpx2.AsyncBaseTransport) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test"),
        transport=transport,
        max_retries=1,
        sleep=SleepRecorder(),
        # As the cassettes were recorded (ADR-0022).
        external_aliases=RECORDED_EXTERNAL_ALIASES,
    )
