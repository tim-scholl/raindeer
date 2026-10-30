"""Classification of a document from its text (ADR-0016): one type or `other`, and a draft flag.

`Alias.SMALL` reads the first `CLASSIFY_PAGES` pages, identifiers redacted (ADR-0017; names and
addresses too on a hosted alias, `intake.egress`), and answers with structured output; no
confidence. The answer decides where intake stops: `other` fails with
`not_recognized`; a type that isn't extracted, or any unsigned draft or offer, with
`unsupported_type` (ADR-0016, amendment 2026-10-13). A document with image pages is classified
the same way, from its OCR text (`intake.paths`; ADR-0016, amendment 2026-10-15).

Model errors (`StructuredOutputError`, `ModelUnavailableError`, ...) pass through; the intake job
maps them to a failure reason (task 3.11).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.intake.egress import outbound
from raindeer.intake.extract import model_text
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.prompts.registry import load

CLASSIFY_PROMPT: Final = ("classify", "v2")
# The golden register extracts open with a cover page and the rental offer's lease starts on
# page 2, so one page is too few.
CLASSIFY_PAGES: Final = 2
# Characters of redacted text; Alias.SMALL runs with an 8k-token context.
CLASSIFY_MAX_CHARS: Final = 6000

# Every DocumentType but UNCLASSIFIED, and `other` (a test keeps them in step).
AnswerType = Literal[
    "kela_decision",
    "incomes_register_extract",
    "payslip",
    "rental_agreement",
    "employment_services_letter",
    "invoice",
    "receipt",
    "other",
]


class ClassifierAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_type: AnswerType
    # An unsigned draft or an offer, not an agreement or decision in force.
    draft: bool


@dataclass(frozen=True, slots=True)
class Classification:
    # None when the model answered `other`.
    document_type: DocumentType | None
    draft: bool
    # Where intake stops; None when the document goes on to extraction.
    failure: DocumentFailureReason | None
    alias: Alias
    prompt_name: str
    prompt_version: str


def classification_failure(
    document_type: DocumentType | None, draft: bool
) -> DocumentFailureReason | None:
    if draft:
        return DocumentFailureReason.UNSUPPORTED_TYPE
    if document_type is None:
        return DocumentFailureReason.NOT_RECOGNIZED
    if document_type not in EXTRACTION_MODELS:
        return DocumentFailureReason.UNSUPPORTED_TYPE
    return None


async def classify(
    client: LlmClient,
    pages: Sequence[str],
    *,
    correlation_id: str | None = None,
) -> Classification:
    """Classify a document from the text of its pages, in page order."""
    prompt = load(*CLASSIFY_PROMPT)
    # Capped after redaction, so the cap never cuts an identifier in half.
    text = model_text(pages[:CLASSIFY_PAGES])[:CLASSIFY_MAX_CHARS]
    result = await client.structured(
        prompt.alias,
        await outbound(client, prompt.alias, prompt.render(document_text=text)),
        ClassifierAnswer,
        prompt.context(correlation_id),
        temperature=prompt.temperature,
    )
    answer = result.output
    document_type = None if answer.document_type == "other" else DocumentType(answer.document_type)
    return Classification(
        document_type=document_type,
        draft=answer.draft,
        failure=classification_failure(document_type, answer.draft),
        alias=result.alias,
        prompt_name=prompt.name,
        prompt_version=prompt.version,
    )
