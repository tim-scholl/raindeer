"""Extraction of a classified document (ADR-0016), from its text or from its page images.

Text path, `extract`: one prompt per type, `extract_<type>`, on `Alias.EXTRACT` with structured
output into the type's model (`domain/extraction`), then the deterministic checks of
`intake/validation.py`. The text is the text layer or OCR text; the caller names the parse path.
Identifiers are always redacted first (ADR-0017); grounding checks the values against that same
text. A hosted alias gets names and addresses redacted too (`intake.egress`, ADR-0022).

Vision path, `extract_vision`: `extract_<type>_vision` on `Alias.VISION` reads the page images,
with no document text; grounding checks its values against the pages' OCR text, so a value the
model read off an image but OCR didn't find needs review (task 3.9).

Model errors pass through, as in `intake.classify`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Final

from pydantic import BaseModel

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import FieldIssue
from raindeer.intake.catalog import document_specs
from raindeer.intake.egress import outbound
from raindeer.intake.parsing import PageImage
from raindeer.intake.validation import validate_extraction
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.types import StructuredResult
from raindeer.prompts.registry import Prompt, load
from raindeer.security.pii import redact_identifiers

EXTRACT_VERSION: Final = "v1"
# A line between pages; no page number, which grounding could read as a value.
PAGE_BREAK: Final = "\n\n---\n\n"


@dataclass(frozen=True, slots=True)
class TextExtraction:
    document_type: DocumentType
    # The type's extraction model, every `needs_review` field set to null. Kept out of repr.
    payload: BaseModel = field(repr=False)
    # The fields that need review and why; names and reason codes, never values.
    issues: tuple[FieldIssue, ...]
    alias: Alias
    prompt_name: str
    prompt_version: str
    parse_path: ParsePath


def model_text(pages: Sequence[str]) -> str:
    """The pages' text as a model is sent it: joined, identifiers redacted."""
    return redact_identifiers(PAGE_BREAK.join(page.strip() for page in pages))


def extract_prompt(document_type: DocumentType) -> Prompt:
    return load(f"extract_{document_type.value}", EXTRACT_VERSION)


def vision_prompt(document_type: DocumentType) -> Prompt:
    return load(f"extract_{document_type.value}_vision", EXTRACT_VERSION)


def _model(document_type: DocumentType) -> type[BaseModel]:
    model = EXTRACTION_MODELS.get(document_type)
    if model is None:
        raise ValueError(f"{document_type} is not extracted (ADR-0016)")
    return model


async def extract(
    client: LlmClient,
    document_type: DocumentType,
    pages: Sequence[str],
    parse_path: ParsePath,
    *,
    received_on: date,
    correlation_id: str | None = None,
) -> TextExtraction:
    """Extract a document of `document_type` from the text of its pages, in page order.

    `received_on` is the day the document was received (Europe/Helsinki), for the date rules.
    """
    model = _model(document_type)
    prompt = extract_prompt(document_type)
    text = model_text(pages)
    result = await client.structured(
        prompt.alias,
        await outbound(client, prompt.alias, prompt.render(document_text=text)),
        model,
        prompt.context(correlation_id),
        temperature=prompt.temperature,
    )
    return _checked(document_type, prompt, result, text, parse_path, received_on)


async def extract_vision(
    client: LlmClient,
    document_type: DocumentType,
    images: Sequence[PageImage],
    ocr_pages: Sequence[str],
    *,
    received_on: date,
    correlation_id: str | None = None,
) -> TextExtraction:
    """Extract a document of `document_type` from its page images, in page order, grounding
    the answer on `ocr_pages`, the OCR text of the same pages."""
    model = _model(document_type)
    prompt = vision_prompt(document_type)
    system, user = prompt.render()
    messages = [system, replace(user, images=tuple(page.part() for page in images))]
    result = await client.structured(
        prompt.alias,
        messages,
        model,
        prompt.context(correlation_id),
        temperature=prompt.temperature,
    )
    text = model_text(ocr_pages)
    return _checked(document_type, prompt, result, text, ParsePath.VISION, received_on)


def _checked(
    document_type: DocumentType,
    prompt: Prompt,
    result: StructuredResult[BaseModel],
    text: str,
    parse_path: ParsePath,
    received_on: date,
) -> TextExtraction:
    """The answer after validation, grounded on `text`."""
    output = _collapsed(result.output)
    checked = validate_extraction(document_specs()[document_type], output, text, received_on)
    issues = tuple(
        FieldIssue(field=path, reason=reason.value)
        for path, reasons in checked.needs_review().items()
        for reason in reasons
    )
    return TextExtraction(
        document_type=document_type,
        payload=checked.payload,
        issues=issues,
        alias=result.alias,
        prompt_name=prompt.name,
        prompt_version=prompt.version,
        parse_path=parse_path,
    )


def _collapsed[T: BaseModel](output: T) -> T:
    """`output` with every whitespace run in its text values as one space: a line break inside a
    name or an address is the document's layout, not its content (task 3.9)."""
    return type(output).model_validate(_collapse(output.model_dump()))


def _collapse(value: object) -> object:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, dict):
        return {key: _collapse(item) for key, item in value.items()}
    # `model_dump` keeps tuple fields (entries, deductions, periods) as tuples.
    if isinstance(value, list | tuple):
        return [_collapse(item) for item in value]
    return value
