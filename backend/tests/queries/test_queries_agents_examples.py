"""docs/api/examples/ validates against the agents' contract (task 7.1) and the review's views
(task 8.7b), and the chat stream's framing follows the AI SDK UI message stream: `data:` lines,
then `data: [DONE]`."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter

from raindeer.api.chat import (
    DONE,
    STREAM_HEADERS,
    ChatStreamPart,
    FinishPart,
    StartPart,
    encode_part,
    encode_stream,
)
from raindeer.domain.ids import new_id
from raindeer.queries.benefits import BenefitsView
from raindeer.queries.catalog import DraftSpecView, OnboardingCatalog, load_catalog
from raindeer.queries.chat import ChatThreadDetail, ChatThreadsView
from raindeer.queries.decisions import DecisionDetail
from raindeer.queries.documents import DocumentDetail
from raindeer.queries.drafts import DraftDetail
from raindeer.queries.explanations import ExplanationView
from raindeer.queries.now import NowView
from raindeer.queries.scenarios import ScenarioDetail, ScenarioResultView
from raindeer.queries.timeline import TimelineView

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
JSON_EXAMPLES: dict[str, type[BaseModel]] = {
    "explanation-ready.json": ExplanationView,
    "explanation-none.json": ExplanationView,
    "explanation-preparing.json": ExplanationView,
    "explanation-recorded.json": ExplanationView,
    "explanation-failed.json": ExplanationView,
    "chat-threads.json": ChatThreadsView,
    "chat-thread.json": ChatThreadDetail,
    "draft.json": DraftDetail,
    "draft-preparing.json": DraftDetail,
    "draft-drafted.json": DraftDetail,
    "draft-text-failed.json": DraftDetail,
    "draft-spec.json": DraftSpecView,
    "draft-spec-appeal.json": DraftSpecView,
    "onboarding-catalog.json": OnboardingCatalog,
    "document-payslip.json": DocumentDetail,
    "document-incomes-register-extract.json": DocumentDetail,
    "document-invoice.json": DocumentDetail,
    "document-rental-agreement.json": DocumentDetail,
    "document-kela-decision.json": DocumentDetail,
    "decision-proposed.json": DecisionDetail,
    "decision-seeded.json": DecisionDetail,
    "benefits-seeded.json": BenefitsView,
    "scenario-preview.json": ScenarioResultView,
    "scenario-saved.json": ScenarioDetail,
    "now-seeded.json": NowView,
    "now-tracked.json": NowView,
    "timeline-tracked.json": TimelineView,
    # The What if assistant's thread (task 11.3), built by test_queries_what_if_examples.py.
    "what-if-thread.json": ChatThreadDetail,
}
SSE_EXAMPLES = ["chat-answer.sse", "chat-referral.sse", "chat-error.sse"]
WHAT_IF_SSE_EXAMPLES = ["what-if-simulation.sse", "what-if-estimate.sse"]
PART: TypeAdapter[ChatStreamPart] = TypeAdapter(ChatStreamPart)
# Parts that may come between the user message and the end of a turn.
PROGRESS = {"data-status", "data-tool"}


def parse_stream(body: bytes) -> list[ChatStreamPart]:
    """The parts of a chat stream; fails unless every event is one `data:` line and the stream
    ends with `[DONE]`."""
    text = body.decode("utf-8")
    assert text.endswith("\n\n")
    events = text[:-2].split("\n\n")
    assert events[-1] == DONE.decode().strip()
    parts = []
    for event in events[:-1]:
        assert event.startswith("data: ") and "\n" not in event, event
        parts.append(PART.validate_json(event.removeprefix("data: ")))
    return parts


def check_sequence(parts: list[ChatStreamPart]) -> None:
    """The order ADR-0023 fixes: start, the user message, progress, then the answer and finish,
    or an error."""
    types = [part.type for part in parts]
    assert types[:2] == ["start", "data-user-message"], types
    if types[-1] == "error":
        middle = types[2:-1]
    else:
        assert types[-2:] == ["data-answer", "finish"], types
        middle = types[2:-2]
    assert set(middle) <= PROGRESS, types


def test_every_example_is_checked() -> None:
    files = {path.name for path in EXAMPLES.iterdir()} - {"README.md"}
    assert files == set(JSON_EXAMPLES) | set(SSE_EXAMPLES) | set(WHAT_IF_SSE_EXAMPLES)


@pytest.mark.parametrize("name", sorted(JSON_EXAMPLES))
def test_a_json_example_is_its_model_exactly(name: str) -> None:
    raw = (EXAMPLES / name).read_text(encoding="utf-8")
    model = JSON_EXAMPLES[name].model_validate_json(raw)
    # Every field present, none extra, values as the API serialises them.
    assert model.model_dump(mode="json", by_alias=True) == json.loads(raw)


def test_the_onboarding_example_is_the_served_catalog() -> None:
    # The frontend's question texts are tested against this file (task 8.6).
    raw = (EXAMPLES / "onboarding-catalog.json").read_text(encoding="utf-8")
    assert load_catalog().onboarding.model_dump(mode="json", by_alias=True) == json.loads(raw)


@pytest.mark.parametrize("name", SSE_EXAMPLES + WHAT_IF_SSE_EXAMPLES)
def test_an_sse_example_is_a_valid_stream(name: str) -> None:
    body = (EXAMPLES / name).read_bytes()
    parts = parse_stream(body)
    check_sequence(parts)
    # Byte for byte what the encoder writes, so the frontend's mocks match the server.
    assert b"".join(encode_part(part) for part in parts) + DONE == body


def test_the_examples_cover_answer_referral_and_error() -> None:
    endings = {}
    for name in SSE_EXAMPLES:
        last = parse_stream((EXAMPLES / name).read_bytes())[-2:]
        endings[name] = last[0].data.kind if last[0].type == "data-answer" else last[-1].type
    assert sorted(endings.values()) == ["answer", "error", "referral"]


def test_a_part_is_one_data_line_with_the_ai_sdk_field_names() -> None:
    message_id = new_id()
    encoded = encode_part(StartPart(message_id=message_id))
    assert encoded == f'data: {{"type":"start","messageId":"{message_id}"}}\n\n'.encode()


async def test_a_stream_ends_with_done() -> None:
    message_id = new_id()

    async def parts() -> AsyncIterator[ChatStreamPart]:
        yield StartPart(message_id=message_id)
        yield FinishPart()

    body = b"".join([chunk async for chunk in encode_stream(parts())])
    assert body.endswith(b"data: [DONE]\n\n")
    assert parse_stream(body) == [StartPart(message_id=message_id), FinishPart()]


def test_the_stream_declares_the_protocol_version() -> None:
    assert STREAM_HEADERS["x-vercel-ai-ui-message-stream"] == "v1"


@pytest.mark.parametrize(
    "line",
    [
        '{"type":"text-delta","id":"t","delta":"Tuki on"}',
        '{"type":"data-status","id":"status","data":{"status":"typing"},"transient":true}',
        '{"type":"error","errorText":"something went wrong"}',
        '{"type":"start","message_id":"019a3c10-0000-7000-8000-000000000007","extra":1}',
        # Tool call ids are the server's, never the provider's.
        '{"type":"data-tool","id":"toolu_01AbC","data":{"name":"get_decision","objects":[]}}',
        # A referral is the catalog entry alone.
        '{"type":"data-answer","id":"answer","data":{"kind":"referral","claims":[],'
        '"removed_claims":0,"referral":null,"objects":[]}}',
        '{"type":"data-answer","id":"answer","data":{"kind":"answer","claims":[],'
        '"removed_claims":0,"referral":{"code":"legal_aid"},"objects":[]}}',
    ],
)
def test_parts_outside_the_contract_are_refused(line: str) -> None:
    # Model tokens never stream (rule 7), statuses and error codes are fixed.
    with pytest.raises(ValueError):
        PART.validate_json(line)
