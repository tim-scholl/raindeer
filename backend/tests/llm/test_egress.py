"""The model egress guard (ADR-0017, task 3.5; ADR-0022, task 5.16).

For an external alias that isn't approved, the client sends only `RedactedText` or `PublicText`,
and images or documents only in synthetic mode. Local aliases and the approved OCR alias take
everything.
"""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from llm_support import (
    CTX,
    ScriptedGateway,
    chat_response,
    embedding_response,
    fixture_response,
    make_client,
    make_tracer,
)
from pydantic import BaseModel, ValidationError

from raindeer.config import Settings
from raindeer.llm.aliases import (
    APPROVED_EXTERNAL_ALIASES,
    DEFAULT_EXTERNAL_ALIASES,
    LOCAL_EXTERNAL_ALIASES,
    Alias,
)
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import EgressRefusedError
from raindeer.llm.types import ImagePart, Message, PdfDocument, ToolCall
from raindeer.prompts.registry import load
from raindeer.security.outbound import outbound_text
from raindeer.security.pii import RedactedText, redact
from raindeer.security.public import public_text

SENTINEL = "TEST SENTINEL-egress-4b1d"
PAGE = b"TEST page bytes SENTINEL-egress-page"
# A text alias moved to a hosted provider, as ADR-0017 anticipates.
EXTERNAL = frozenset({Alias.EXTRACT, Alias.VISION, Alias.EMBED, Alias.RERANK, Alias.OCR})
DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"


class Rent(BaseModel):
    amount: str


def _redacted(text: str = SENTINEL) -> RedactedText:
    return redact(text)


type Call = Callable[[LlmClient, Alias, str], Awaitable[object]]


async def _chat(client: LlmClient, alias: Alias, text: str) -> object:
    return await client.chat(alias, [Message("system", text), Message("user", text)], CTX)


async def _structured(client: LlmClient, alias: Alias, text: str) -> object:
    return await client.structured(alias, [Message("user", text)], Rent, CTX)


async def _embed(client: LlmClient, alias: Alias, text: str) -> object:
    return await client.embed(alias, [text, text], CTX)


async def _rerank(client: LlmClient, alias: Alias, text: str) -> object:
    return await client.rerank(alias, text, [text, text, text], CTX)  # the fixture ranks three


TEXT_CALLS: list[tuple[str, Call, Alias, Callable[[], Any]]] = [
    ("chat", _chat, Alias.EXTRACT, lambda: chat_response("TEST answer")),
    ("structured", _structured, Alias.EXTRACT, lambda: chat_response('{"amount": "1"}')),
    ("embed", _embed, Alias.EMBED, lambda: embedding_response({0: [0.1], 1: [0.2]})),
    ("rerank", _rerank, Alias.RERANK, lambda: fixture_response("rerank_response.json")),
]
TEXT_CALL_IDS = [name for name, *_ in TEXT_CALLS]


# --- text ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "call", "alias", "reply"), TEXT_CALLS, ids=TEXT_CALL_IDS)
async def test_plain_text_to_an_external_alias_is_refused_before_sending(
    name: str, call: Call, alias: Alias, reply: Callable[[], Any]
) -> None:
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError) as raised:
            await call(client, alias, SENTINEL)
    assert gateway.requests == []
    assert raised.value.reason == "unredacted_text"
    assert raised.value.alias is alias
    assert "SENTINEL" not in str(raised.value) + repr(raised.value)


@pytest.mark.parametrize(("name", "call", "alias", "reply"), TEXT_CALLS, ids=TEXT_CALL_IDS)
async def test_redacted_text_to_an_external_alias_is_sent(
    name: str, call: Call, alias: Alias, reply: Callable[[], Any]
) -> None:
    gateway = ScriptedGateway([reply()])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await call(client, alias, _redacted())
    assert len(gateway.requests) == 1


@pytest.mark.parametrize(("name", "call", "alias", "reply"), TEXT_CALLS, ids=TEXT_CALL_IDS)
async def test_plain_text_to_a_local_alias_is_sent(
    name: str, call: Call, alias: Alias, reply: Callable[[], Any]
) -> None:
    gateway = ScriptedGateway([reply()])
    async with make_client(gateway) as client:  # the local mapping: only raindeer-ocr is external
        await call(client, alias, SENTINEL)
    assert len(gateway.requests) == 1


@pytest.mark.parametrize(("name", "call", "alias", "reply"), TEXT_CALLS, ids=TEXT_CALL_IDS)
async def test_public_text_to_an_external_alias_is_sent(
    name: str, call: Call, alias: Alias, reply: Callable[[], Any]
) -> None:
    gateway = ScriptedGateway([reply()])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await call(client, alias, public_text(SENTINEL))
    assert len(gateway.requests) == 1


async def test_public_and_redacted_text_together_are_sent() -> None:
    # A rerank: the query redacted, the corpus passages public (ADR-0022).
    gateway = ScriptedGateway([fixture_response("rerank_response.json")])
    passages = [public_text(f"TEST passage {i}") for i in range(3)]
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await client.rerank(Alias.RERANK, _redacted(), passages, CTX)
    assert len(gateway.requests) == 1


async def test_a_plain_document_among_public_ones_is_refused() -> None:
    gateway = ScriptedGateway([])
    passages = [public_text("TEST passage"), "TEST user words", public_text("TEST passage")]
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError):
            await client.rerank(Alias.RERANK, _redacted(), passages, CTX)
    assert gateway.requests == []


@pytest.mark.parametrize(("name", "call", "alias", "reply"), TEXT_CALLS, ids=TEXT_CALL_IDS)
async def test_outbound_text_to_an_external_alias_is_sent(
    name: str, call: Call, alias: Alias, reply: Callable[[], Any]
) -> None:
    # Corpus text as it is, the user's words redacted, joined (ADR-0023).
    gateway = ScriptedGateway([reply()])
    joined = outbound_text(public_text("TEST hallintolaki 434/2003 6 §: "), _redacted())
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await call(client, alias, joined)
    assert len(gateway.requests) == 1


def test_outbound_text_refuses_a_plain_str_part() -> None:
    with pytest.raises(TypeError):
        outbound_text(public_text("TEST passage: "), SENTINEL)  # type: ignore[arg-type]


async def test_outbound_text_changed_after_joining_is_refused() -> None:
    gateway = ScriptedGateway([])
    changed = outbound_text(public_text("TEST passage: "), _redacted()) + SENTINEL
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError):
            await client.chat(Alias.EXTRACT, [Message("user", changed)], CTX)
    assert gateway.requests == []


def _tool_loop(arguments: str, result: str) -> list[Message]:
    call = ToolCall(id="call_1", name="look_up", arguments=arguments)
    return [
        Message("user", _redacted()),
        Message("assistant", "", tool_calls=(call,)),
        Message("tool", result, tool_call_id="call_1"),
    ]


@pytest.mark.parametrize(
    ("arguments", "result"),
    [(SENTINEL, _redacted()), (_redacted(), SENTINEL)],
    ids=["plain-arguments", "plain-result"],
)
async def test_a_plain_tool_call_or_result_to_an_external_alias_is_refused(
    arguments: str, result: str
) -> None:
    # The model's own arguments go back too: the agents redact them like any text (ADR-0023).
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError):
            await client.chat(Alias.EXTRACT, _tool_loop(arguments, result), CTX)
    assert gateway.requests == []


async def test_a_redacted_tool_loop_to_an_external_alias_is_sent() -> None:
    # The assistant's empty text next to its calls carries nothing and passes.
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await client.chat(Alias.EXTRACT, _tool_loop(_redacted(), _redacted()), CTX)
    assert len(gateway.requests) == 1


async def test_a_registry_prompt_with_its_user_message_redacted_is_sent() -> None:
    # The system text is committed prompt text without values: public (ADR-0022).
    system, user = load("classify", "v2").render(document_text="TEST Vuokrasopimus")
    gateway = ScriptedGateway([chat_response('{"amount": "1"}')])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await client.structured(
            Alias.EXTRACT, [system, Message("user", redact(user.content))], Rent, CTX
        )
    assert len(gateway.requests) == 1


@pytest.mark.parametrize(
    ("alias", "external", "expected"),
    [
        (Alias.EXTRACT, EXTERNAL, True),
        (Alias.EMBED, EXTERNAL, True),
        (Alias.OCR, EXTERNAL, False),  # approved
        (Alias.EXTRACT, LOCAL_EXTERNAL_ALIASES, False),  # local
        (Alias.OCR, LOCAL_EXTERNAL_ALIASES, False),
    ],
)
async def test_requires_redaction_for_external_aliases_that_are_not_approved(
    alias: Alias, external: frozenset[Alias], expected: bool
) -> None:
    async with make_client(ScriptedGateway([]), external_aliases=external) as client:
        assert client.requires_redaction(alias) is expected


async def test_one_plain_message_among_redacted_ones_is_refused() -> None:
    # A prompt template is message text too: it goes through `redact` like the document.
    gateway = ScriptedGateway([])
    messages = [Message("system", "TEST instructions"), Message("user", _redacted())]
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError):
            await client.chat(Alias.EXTRACT, messages, CTX)
    assert gateway.requests == []


async def test_redacted_text_changed_after_redaction_is_refused() -> None:
    gateway = ScriptedGateway([])
    changed = "Ohje: " + _redacted()
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError):
            await client.chat(Alias.EXTRACT, [Message("user", changed)], CTX)


async def test_synthetic_mode_does_not_lift_the_text_rule() -> None:
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL, synthetic_data_only=True) as client:
        with pytest.raises(EgressRefusedError) as raised:
            await _chat(client, Alias.EXTRACT, SENTINEL)
    assert raised.value.reason == "unredacted_text"


async def test_the_structured_retry_of_a_redacted_call_is_sent() -> None:
    # The retry adds the model's answer and the correction text, both plain strings.
    gateway = ScriptedGateway([chat_response("not json"), chat_response('{"amount": "1"}')])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        result = await _structured(client, Alias.EXTRACT, _redacted())
    assert result.repaired  # type: ignore[attr-defined]
    assert len(gateway.requests) == 2


async def test_plain_text_to_the_approved_ocr_alias_is_sent() -> None:
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await _chat(client, Alias.OCR, SENTINEL)
    assert len(gateway.requests) == 1


# --- images and documents --------------------------------------------------------------------


def _image_message() -> Message:
    return Message("user", _redacted(), images=(ImagePart("image/png", PAGE),))


async def test_an_image_to_an_external_alias_is_refused_even_with_redacted_text() -> None:
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError) as raised:
            await client.chat(Alias.VISION, [_image_message()], CTX)
        with pytest.raises(EgressRefusedError):
            await client.structured(Alias.VISION, [_image_message()], Rent, CTX)
    assert raised.value.reason == "image"
    assert gateway.requests == []


@pytest.mark.parametrize(
    ("document", "reason"),
    [(ImagePart("image/png", PAGE), "image"), (PdfDocument(PAGE), "document")],
)
async def test_ocr_to_an_external_alias_that_is_not_approved_is_refused(
    document: ImagePart | PdfDocument, reason: str
) -> None:
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        with pytest.raises(EgressRefusedError) as raised:
            await client.ocr(Alias.VISION, document, CTX)
    assert raised.value.reason == reason
    assert gateway.requests == []


async def test_synthetic_mode_allows_images_and_documents() -> None:
    gateway = ScriptedGateway(
        [
            chat_response("TEST answer"),
            fixture_response("ocr_response.json"),
            fixture_response("ocr_response.json"),
        ]
    )
    async with make_client(gateway, external_aliases=EXTERNAL, synthetic_data_only=True) as client:
        await client.chat(Alias.VISION, [_image_message()], CTX)
        await client.ocr(Alias.VISION, ImagePart("image/png", PAGE), CTX)
        await client.ocr(Alias.VISION, PdfDocument(PAGE), CTX)
    assert len(gateway.requests) == 3


@pytest.mark.parametrize("document", [ImagePart("image/png", PAGE), PdfDocument(PAGE)])
async def test_the_approved_ocr_alias_takes_images_and_documents(
    document: ImagePart | PdfDocument,
) -> None:
    gateway = ScriptedGateway([fixture_response("ocr_response.json")])
    async with make_client(gateway, external_aliases=EXTERNAL) as client:
        await client.ocr(Alias.OCR, document, CTX)
    assert len(gateway.requests) == 1


async def test_images_to_a_local_alias_are_sent() -> None:
    gateway = ScriptedGateway([chat_response("TEST answer")])
    message = Message("user", SENTINEL, images=(ImagePart("image/png", PAGE),))
    async with make_client(gateway) as client:
        await client.chat(Alias.VISION, [message], CTX)
    assert len(gateway.requests) == 1


# --- trace and log ---------------------------------------------------------------------------


async def test_a_refused_call_leaves_no_trace() -> None:
    # The log line is checked in test_no_text_in_logs.py, where the app's logging is set up.
    traced = make_tracer(content=True)
    gateway = ScriptedGateway([])
    async with make_client(gateway, external_aliases=EXTERNAL, tracer=traced.tracer) as client:
        with pytest.raises(EgressRefusedError):
            await _chat(client, Alias.EXTRACT, SENTINEL)
    assert traced.spans() == []


# --- settings --------------------------------------------------------------------------------


def test_the_approved_default_and_local_external_aliases() -> None:
    # Changing a set needs a reviewed commit that cites ADR-0017 or ADR-0022.
    assert frozenset({Alias.OCR}) == APPROVED_EXTERNAL_ALIASES
    # Every alias is hosted on the development and showcase mappings (ADR-0022).
    assert frozenset(Alias) == DEFAULT_EXTERNAL_ALIASES
    # Only raindeer-ocr is hosted on the local mapping.
    assert frozenset({Alias.OCR}) == LOCAL_EXTERNAL_ALIASES


def test_settings_default_to_every_alias_and_no_synthetic_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RAINDEER_LLM_EXTERNAL_ALIASES", raising=False)
    monkeypatch.delenv("RAINDEER_SYNTHETIC_DATA_ONLY", raising=False)
    settings = Settings(database_url=DATABASE_URL)
    assert settings.llm_external_aliases == DEFAULT_EXTERNAL_ALIASES
    assert settings.synthetic_data_only is False


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("raindeer-ocr", frozenset({Alias.OCR})),
        ("raindeer-extract, raindeer-ocr", frozenset({Alias.EXTRACT, Alias.OCR})),
        ("raindeer-extract,raindeer-vision,", frozenset({Alias.EXTRACT, Alias.VISION})),
        ("", frozenset()),
    ],
)
def test_external_aliases_are_read_comma_separated(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: frozenset[Alias]
) -> None:
    monkeypatch.setenv("RAINDEER_LLM_EXTERNAL_ALIASES", value)
    assert Settings(database_url=DATABASE_URL).llm_external_aliases == expected


def test_an_unknown_external_alias_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_LLM_EXTERNAL_ALIASES", "raindeer-ocr,raindeer-unknown")
    with pytest.raises(ValidationError):
        Settings(database_url=DATABASE_URL)


async def test_the_client_from_settings_applies_both_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAINDEER_LLM_EXTERNAL_ALIASES", "raindeer-vision")
    monkeypatch.setenv("RAINDEER_SYNTHETIC_DATA_ONLY", "true")
    settings = Settings(
        database_url=DATABASE_URL, llm_base_url="http://gateway.test", llm_api_key="sk-test"
    )
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with LlmClient.from_settings(settings, transport=gateway.transport()) as client:
        with pytest.raises(EgressRefusedError):
            await _chat(client, Alias.VISION, SENTINEL)
        await client.chat(Alias.VISION, [_image_message()], CTX)
    assert len(gateway.requests) == 1
