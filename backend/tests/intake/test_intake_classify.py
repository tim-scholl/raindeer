"""Classification (task 3.8): the answer, its outcome and what the classifier is sent, on a
local alias and on a hosted one (ADR-0017, ADR-0022)."""

import json
from typing import Any, get_args

import httpx2
import pytest
from pydantic import SecretStr

from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.intake.catalog import document_specs
from raindeer.intake.classify import (
    CLASSIFY_MAX_CHARS,
    CLASSIFY_PAGES,
    CLASSIFY_PROMPT,
    AnswerType,
    ClassifierAnswer,
    classification_failure,
    classify,
)
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.prompts.registry import load

# A valid TEST henkilötunnus (checksum D), as in the security tests.
HETU = "140392-937D"


def chat_answer(content: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1_790_000_000,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
        },
    )


class Gateway:
    """Answers every request with one classifier answer; keeps the request bodies."""

    def __init__(self, document_type: str, draft: bool = False) -> None:
        self.answer = json.dumps({"document_type": document_type, "draft": draft})
        self.requests: list[dict[str, Any]] = []

    def client(self, external: frozenset[Alias] = RECORDED_EXTERNAL_ALIASES) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=external,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return chat_answer(self.answer)

    def user_text(self) -> str:
        (request,) = self.requests
        content: str = request["messages"][-1]["content"]
        return content


def test_the_answer_offers_every_classified_type_and_other() -> None:
    offered = set(get_args(AnswerType))

    assert offered == {t.value for t in DocumentType if t is not DocumentType.UNCLASSIFIED} | {
        "other"
    }


@pytest.mark.parametrize(
    ("document_type", "draft", "failure"),
    [
        (DocumentType.KELA_DECISION, False, None),
        (DocumentType.INCOMES_REGISTER_EXTRACT, False, None),
        (DocumentType.PAYSLIP, False, None),
        (DocumentType.RENTAL_AGREEMENT, False, None),
        (DocumentType.INVOICE, False, None),
        (DocumentType.EMPLOYMENT_SERVICES_LETTER, False, DocumentFailureReason.UNSUPPORTED_TYPE),
        (DocumentType.RECEIPT, False, DocumentFailureReason.UNSUPPORTED_TYPE),
        (None, False, DocumentFailureReason.NOT_RECOGNIZED),
        # A draft or an offer is never extracted, whatever its type (ADR-0016, 2026-10-13).
        (DocumentType.RENTAL_AGREEMENT, True, DocumentFailureReason.UNSUPPORTED_TYPE),
        (DocumentType.PAYSLIP, True, DocumentFailureReason.UNSUPPORTED_TYPE),
        (None, True, DocumentFailureReason.UNSUPPORTED_TYPE),
    ],
)
def test_failure_by_type_and_draft(
    document_type: DocumentType | None, draft: bool, failure: DocumentFailureReason | None
) -> None:
    assert classification_failure(document_type, draft) is failure


async def test_classify_returns_type_draft_and_failure() -> None:
    gateway = Gateway("rental_agreement", draft=True)
    async with gateway.client() as client:
        result = await classify(client, ["TEST vuokrasopimus, luonnos"])

    assert result.document_type is DocumentType.RENTAL_AGREEMENT
    assert result.draft
    assert result.failure is DocumentFailureReason.UNSUPPORTED_TYPE
    assert result.alias is Alias.SMALL
    assert (result.prompt_name, result.prompt_version) == CLASSIFY_PROMPT


async def test_other_is_no_type() -> None:
    gateway = Gateway("other")
    async with gateway.client() as client:
        result = await classify(client, ["TEST kuntosalin uutiskirje"])

    assert result.document_type is None
    assert result.failure is DocumentFailureReason.NOT_RECOGNIZED


async def test_classify_sends_the_first_pages_only() -> None:
    pages = [f"TEST page text number {index}" for index in range(CLASSIFY_PAGES + 2)]
    gateway = Gateway("payslip")
    async with gateway.client() as client:
        await classify(client, pages)

    sent = gateway.user_text()
    assert all(page in sent for page in pages[:CLASSIFY_PAGES])
    assert all(page not in sent for page in pages[CLASSIFY_PAGES:])


async def test_classify_sends_structured_output_at_temperature_zero() -> None:
    gateway = Gateway("payslip")
    async with gateway.client() as client:
        await classify(client, ["TEST palkkalaskelma"])

    (request,) = gateway.requests
    assert request["model"] == Alias.SMALL.value
    assert request["temperature"] == 0
    schema = request["response_format"]["json_schema"]
    assert schema["schema"] == ClassifierAnswer.model_json_schema()


async def test_classify_caps_the_text_after_redacting() -> None:
    # The identity code straddles the cap: cut first, its first 8 characters would go out.
    page = "T" * (CLASSIFY_MAX_CHARS - 9) + " " + HETU + " loppu"
    gateway = Gateway("other")
    async with gateway.client() as client:
        await classify(client, [page])

    sent = gateway.user_text()
    assert HETU[:5] not in sent
    assert "[HETU]" in sent
    assert "loppu" not in sent


async def test_classify_redacts_identifiers() -> None:
    gateway = Gateway("kela_decision")
    async with gateway.client() as client:
        await classify(client, [f"TEST Kela päätös, hakija {HETU}"])

    sent = gateway.user_text()
    assert HETU not in sent
    assert "[HETU]" in sent


async def test_classify_redacts_names_for_a_hosted_alias() -> None:
    gateway = Gateway("kela_decision")
    async with gateway.client(DEFAULT_EXTERNAL_ALIASES) as client:
        await classify(client, [f"TEST Kela päätös. Hei Matti Virtanen, {HETU}"])

    sent = gateway.user_text()
    assert "Virtanen" not in sent and "[NAME]" in sent
    assert HETU not in sent and "Kela" in sent


async def test_classify_keeps_names_for_a_local_alias() -> None:
    gateway = Gateway("kela_decision")
    async with gateway.client() as client:
        await classify(client, ["TEST Kela päätös. Hei Matti Virtanen."])

    assert "Matti Virtanen" in gateway.user_text()


def test_the_prompt_names_every_spec_hint() -> None:
    prompt = load(*CLASSIFY_PROMPT)
    text = prompt.system + prompt.user_template
    missing = [
        hint
        for spec in document_specs().values()
        for hints in (spec.hints.fi, spec.hints.sv)
        for hint in hints
        if hint not in text
    ]

    assert not missing
    assert prompt.alias is Alias.SMALL
    assert prompt.temperature == 0
