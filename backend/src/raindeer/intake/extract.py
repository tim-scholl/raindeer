"""Extraction of a classified document from its text (ADR-0016).

One prompt per type, `extract_<type>`, on `Alias.EXTRACT` with structured output into the
type's model (`domain/extraction`), then the deterministic checks of `intake/validation.py`.
The text is the text layer here, or OCR text on the image path (task 3.9); the caller names the
parse path. Identifiers are always redacted first (ADR-0017); grounding checks the values
against that same text, the one the model read.

Model errors pass through, as in `intake.classify`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from pydantic import BaseModel

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import FieldIssue
from raindeer.intake.catalog import document_specs
from raindeer.intake.validation import validate_extraction
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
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
    model = EXTRACTION_MODELS.get(document_type)
    if model is None:
        raise ValueError(f"{document_type} is not extracted (ADR-0016)")
    prompt = extract_prompt(document_type)
    text = model_text(pages)
    result = await client.structured(
        prompt.alias,
        prompt.render(document_text=text),
        model,
        prompt.context(correlation_id),
        temperature=prompt.temperature,
    )
    checked = validate_extraction(document_specs()[document_type], result.output, text, received_on)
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
