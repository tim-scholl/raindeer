"""Extraction (tasks 3.8, 3.9): structured answer, validation, and what the model is sent, on the
text path and the vision path."""

import base64
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.rental_agreement import RentalAgreementExtraction
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import FieldIssue
from raindeer.domain.values import Money
from raindeer.intake.catalog import document_specs
from raindeer.intake.extract import (
    EXTRACT_VERSION,
    extract,
    extract_prompt,
    extract_vision,
    vision_prompt,
)
from raindeer.intake.parsing import PageImage
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import EgressRefusedError

HETU = "140392-937D"
RECEIVED = date(2026, 9, 1)
LEASE_PAGES = [
    "TEST VUOKRASOPIMUS\nVuokralainen: Testi Henkilö, " + HETU,
    "Vuokrasuhde alkaa 1.10.2026 ja on voimassa toistaiseksi.\n"
    "Vuokra 650,00 € kuukaudessa. Vesimaksu 20,00 € kuukaudessa.\n"
    "Vuokravakuus 1 300,00 €. Kunta: Tampere.",
]
PAGE_IMAGES = [PageImage(0, b"TEST png page 0"), PageImage(1, b"TEST png page 1")]
# 900,00 € is in no page: the grounding check must catch it.
LEASE_ANSWER: dict[str, Any] = {
    "signed_date": None,
    "start_date": "2026-10-01",
    "end_date": None,
    "rent_monthly": {"cents": 65000, "currency": "EUR"},
    "utilities_monthly": {"cents": 2000, "currency": "EUR"},
    "deposit": {"cents": 90000, "currency": "EUR"},
    "municipality": "Tampere",
}


class Gateway:
    """Answers every request with one JSON answer; keeps the request bodies."""

    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = json.dumps(answer)
        self.requests: list[dict[str, Any]] = []

    def client(
        self, external: frozenset[Alias] = RECORDED_EXTERNAL_ALIASES, *, synthetic: bool = False
    ) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=external,
            synthetic_data_only=synthetic,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        message = {"role": "assistant", "content": self.answer}
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1_790_000_000,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            },
        )


async def run_lease(parse_path: ParsePath = ParsePath.TEXT_LAYER) -> tuple[Any, Gateway]:
    gateway = Gateway(LEASE_ANSWER)
    async with gateway.client() as client:
        result = await extract(
            client, DocumentType.RENTAL_AGREEMENT, LEASE_PAGES, parse_path, received_on=RECEIVED
        )
    return result, gateway


async def test_extract_returns_the_validated_payload_and_its_issues() -> None:
    result, _ = await run_lease()

    assert isinstance(result.payload, RentalAgreementExtraction)
    assert result.payload.rent_monthly == Money(cents=65000)
    assert result.payload.municipality == "Tampere"
    # The invented deposit is dropped from the payload and reported, without its value.
    assert result.payload.deposit is None
    # A null critical field is `missing` too; for end_date that means open-ended (intake.facts).
    assert set(result.issues) == {
        FieldIssue(field="deposit", reason="not_in_text"),
        FieldIssue(field="end_date", reason="missing"),
    }
    assert result.document_type is DocumentType.RENTAL_AGREEMENT
    assert result.alias is Alias.EXTRACT
    assert (result.prompt_name, result.prompt_version) == ("extract_rental_agreement", "v1")
    assert result.parse_path is ParsePath.TEXT_LAYER


async def test_the_parse_path_is_passed_through() -> None:
    result, _ = await run_lease(ParsePath.OCR_HOSTED)

    assert result.parse_path is ParsePath.OCR_HOSTED


@pytest.mark.parametrize("vision", [False, True])
async def test_a_line_break_in_a_text_value_becomes_a_space(vision: bool) -> None:
    gateway = Gateway(LEASE_ANSWER | {"municipality": "Tampere\n  TEST keskusta"})
    async with gateway.client() as client:
        if vision:
            result = await extract_vision(
                client,
                DocumentType.RENTAL_AGREEMENT,
                PAGE_IMAGES,
                LEASE_PAGES,
                received_on=RECEIVED,
            )
        else:
            result = await extract(
                client,
                DocumentType.RENTAL_AGREEMENT,
                LEASE_PAGES,
                ParsePath.TEXT_LAYER,
                received_on=RECEIVED,
            )

    assert result.payload.municipality == "Tampere TEST keskusta"
    # Dates and amounts come through unchanged.
    assert result.payload.start_date == date(2026, 10, 1)
    assert result.payload.rent_monthly == Money(cents=65000)


async def test_a_line_break_in_a_nested_text_value_becomes_a_space() -> None:
    answer = json.loads(
        (Path(__file__).parent / "samples" / "incomes_register_extract.json").read_text()
    )
    answer["entries"][0]["payer"] = "TEST\n  Oy"
    gateway = Gateway(answer)
    async with gateway.client() as client:
        result = await extract(
            client,
            DocumentType.INCOMES_REGISTER_EXTRACT,
            ["TEST Tulorekisteriote"],
            ParsePath.TEXT_LAYER,
            received_on=RECEIVED,
        )

    assert result.payload.entries[0].payer == "TEST Oy"


async def test_extract_sends_every_page_redacted_at_temperature_zero() -> None:
    _, gateway = await run_lease()

    (request,) = gateway.requests
    sent = request["messages"][-1]["content"]
    assert "650,00" in sent and "Kunta: Tampere" in sent
    assert HETU not in sent and "[HETU]" in sent
    assert request["model"] == Alias.EXTRACT.value
    assert request["temperature"] == 0
    schema = request["response_format"]["json_schema"]["schema"]
    assert schema == RentalAgreementExtraction.model_json_schema()


async def test_extract_redacts_names_for_a_hosted_alias_and_grounds_on_the_text() -> None:
    gateway = Gateway(LEASE_ANSWER)
    pages = [LEASE_PAGES[0] + "\nVuokranantaja: Matti Virtanen", LEASE_PAGES[1]]
    async with gateway.client(DEFAULT_EXTERNAL_ALIASES) as client:
        result = await extract(
            client, DocumentType.RENTAL_AGREEMENT, pages, ParsePath.TEXT_LAYER, received_on=RECEIVED
        )

    (request,) = gateway.requests
    sent = request["messages"][-1]["content"]
    assert "Virtanen" not in sent and "[NAME]" in sent
    assert HETU not in sent and "650,00" in sent and "Kunta: Tampere" in sent
    # Grounding is unchanged: the values are checked against the identifier-redacted text.
    assert result.payload.rent_monthly == Money(cents=65000)
    assert result.payload.municipality == "Tampere"
    assert FieldIssue(field="deposit", reason="not_in_text") in result.issues


async def test_extract_vision_on_a_hosted_alias_needs_synthetic_mode() -> None:
    # Its prompt has no values: system and user text are public, the page images aren't.
    gateway = Gateway(LEASE_ANSWER)
    async with gateway.client(DEFAULT_EXTERNAL_ALIASES) as client:
        with pytest.raises(EgressRefusedError) as raised:
            await extract_vision(
                client,
                DocumentType.RENTAL_AGREEMENT,
                PAGE_IMAGES,
                LEASE_PAGES,
                received_on=RECEIVED,
            )
    assert raised.value.reason == "image"
    assert gateway.requests == []

    async with gateway.client(DEFAULT_EXTERNAL_ALIASES, synthetic=True) as client:
        await extract_vision(
            client, DocumentType.RENTAL_AGREEMENT, PAGE_IMAGES, LEASE_PAGES, received_on=RECEIVED
        )
    assert len(gateway.requests) == 1


@pytest.mark.parametrize(
    "document_type",
    [
        DocumentType.EMPLOYMENT_SERVICES_LETTER,
        DocumentType.RECEIPT,
        DocumentType.UNCLASSIFIED,
    ],
)
async def test_a_type_without_a_schema_is_refused(document_type: DocumentType) -> None:
    gateway = Gateway(LEASE_ANSWER)
    async with gateway.client() as client:
        with pytest.raises(ValueError, match="not extracted"):
            await extract(
                client, document_type, LEASE_PAGES, ParsePath.TEXT_LAYER, received_on=RECEIVED
            )

    assert gateway.requests == []


@pytest.mark.parametrize("document_type", list(EXTRACTION_MODELS))
def test_each_prompt_names_every_field_of_its_spec(document_type: DocumentType) -> None:
    prompt = extract_prompt(document_type)
    text = prompt.system + prompt.user_template
    fields = document_specs()[document_type].flat_fields()
    unnamed = [path for path in fields if path.rsplit(".", 1)[-1].removesuffix("[]") not in text]

    assert not unnamed
    assert prompt.version == EXTRACT_VERSION
    assert prompt.alias is Alias.EXTRACT
    assert prompt.temperature == 0


# --- Vision path (task 3.9) ---


async def run_lease_vision(ocr_pages: list[str]) -> tuple[Any, Gateway]:
    gateway = Gateway(LEASE_ANSWER)
    async with gateway.client() as client:
        result = await extract_vision(
            client,
            DocumentType.RENTAL_AGREEMENT,
            PAGE_IMAGES,
            ocr_pages,
            received_on=RECEIVED,
        )
    return result, gateway


async def test_a_vision_value_absent_from_the_ocr_text_needs_review() -> None:
    result, _ = await run_lease_vision(LEASE_PAGES)

    assert isinstance(result.payload, RentalAgreementExtraction)
    assert result.payload.rent_monthly == Money(cents=65000)
    assert result.payload.deposit is None
    assert FieldIssue(field="deposit", reason="not_in_text") in result.issues
    assert result.parse_path is ParsePath.VISION
    assert result.alias is Alias.VISION
    assert (result.prompt_name, result.prompt_version) == ("extract_rental_agreement_vision", "v1")


async def test_a_vision_value_in_the_ocr_text_passes() -> None:
    ocr_pages = [LEASE_PAGES[0], LEASE_PAGES[1].replace("1 300,00", "900,00")]
    result, _ = await run_lease_vision(ocr_pages)

    assert result.payload.deposit == Money(cents=90000)
    assert FieldIssue(field="deposit", reason="not_in_text") not in result.issues


async def test_vision_sends_the_page_images_and_only_the_prompt_text() -> None:
    _, gateway = await run_lease_vision(LEASE_PAGES)

    (request,) = gateway.requests
    system, user = vision_prompt(DocumentType.RENTAL_AGREEMENT).render()
    first, second = request["messages"]
    assert first == {"role": "system", "content": system.content}
    text_part, *image_parts = second["content"]
    # No document text goes with the images: the OCR text is for grounding only.
    assert text_part == {"type": "text", "text": user.content}
    prefix = "data:image/png;base64,"
    sent = [base64.b64decode(part["image_url"]["url"].removeprefix(prefix)) for part in image_parts]
    assert sent == [page.data for page in PAGE_IMAGES]
    assert request["model"] == Alias.VISION.value
    assert request["temperature"] == 0
    schema = request["response_format"]["json_schema"]["schema"]
    assert schema == RentalAgreementExtraction.model_json_schema()


async def test_vision_refuses_a_type_without_a_schema() -> None:
    gateway = Gateway(LEASE_ANSWER)
    async with gateway.client() as client:
        with pytest.raises(ValueError, match="not extracted"):
            await extract_vision(
                client, DocumentType.RECEIPT, PAGE_IMAGES, LEASE_PAGES, received_on=RECEIVED
            )

    assert gateway.requests == []


@pytest.mark.parametrize("document_type", list(EXTRACTION_MODELS))
def test_each_vision_prompt_names_every_field_and_takes_no_text(
    document_type: DocumentType,
) -> None:
    prompt = vision_prompt(document_type)
    text = prompt.system + prompt.user_template
    fields = document_specs()[document_type].flat_fields()
    unnamed = [path for path in fields if path.rsplit(".", 1)[-1].removesuffix("[]") not in text]

    assert not unnamed
    # Vision requests are too large for the cassettes to keep their body, so the leak check
    # relies on this: the only text sent is the fixed prompt (task 3.9).
    assert prompt.placeholders == frozenset()
    assert prompt.version == EXTRACT_VERSION
    assert prompt.alias is Alias.VISION
    assert prompt.temperature == 0
