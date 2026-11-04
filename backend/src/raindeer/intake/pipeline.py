"""One document's file through intake (ADR-0015, ADR-0016): parse → text → classify → extract.

No database: the intake job (`raindeer.worker.intake`) reads the file, runs this, and records the
outcome with a command. The outcome is the extraction, or a failure with its reason code:
- a file that can't be read: `unreadable`;
- a document of no known type, or one that isn't extracted, or a draft: classification's reason;
- a model answer that can't be used (invalid structured output twice, a rejected request, a
  transcription cut off, egress refused): `extraction_failed`.

`ModelUnavailableError` passes through: the job retries it, and only its last attempt fails the
document with `models_unavailable`. A spent gateway budget (a rejected request with `reason`
`budget_exceeded`) fails it with `models_unavailable` at once: not the document's fault, and a
retry by the queue can't help; the user retries it once the cap is raised (task 7.4b).
"""

import asyncio
from dataclasses import dataclass
from datetime import date
from typing import Final, get_args

import structlog

from raindeer.commands.register_document import DocumentMime
from raindeer.config import IntakeImagePath
from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.intake.classify import classify
from raindeer.intake.extract import TextExtraction
from raindeer.intake.ocr import OcrProvider, TranscriptionCutOffError
from raindeer.intake.parsing import UnreadableDocumentError, parse
from raindeer.intake.paths import extract_document, read_text
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import (
    BUDGET_EXCEEDED,
    EgressRefusedError,
    ModelRequestError,
    StructuredOutputError,
)

logger = structlog.get_logger(__name__)

# Model answers intake can't use; a retry of the same document may still succeed.
EXTRACTION_FAILURES: Final = (
    StructuredOutputError,
    ModelRequestError,
    TranscriptionCutOffError,
    EgressRefusedError,
)


@dataclass(frozen=True, slots=True)
class IntakeModels:
    """What the pipeline calls; the worker builds it once from the settings."""

    llm: LlmClient
    ocr: OcrProvider
    image_path: IntakeImagePath


@dataclass(frozen=True, slots=True)
class IntakeFailure:
    reason: DocumentFailureReason
    # The type classification gave, if it got that far.
    document_type: DocumentType | None = None


async def run_pipeline(
    models: IntakeModels,
    data: bytes,
    mime: str,
    *,
    received_on: date,
    correlation_id: str,
) -> TextExtraction | IntakeFailure:
    """Extract the document in `data`; `received_on` is its Helsinki receipt date (date rules)."""
    document_mime = _document_mime(mime)
    if document_mime is None:
        return IntakeFailure(DocumentFailureReason.UNREADABLE)
    document_type: DocumentType | None = None
    try:
        # PDFium and Pillow are CPU bound; `intake.paths` renders off the loop the same way.
        parsed = await asyncio.to_thread(parse, data, document_mime)
        text = await read_text(data, parsed, models.ocr, correlation_id=correlation_id)
        classification = await classify(models.llm, text.pages, correlation_id=correlation_id)
        if classification.failure is not None:
            return IntakeFailure(classification.failure, classification.document_type)
        document_type = classification.document_type
        assert document_type is not None  # no failure means a type that is extracted
        return await extract_document(
            models.llm,
            document_type,
            data,
            parsed,
            text,
            models.image_path,
            received_on=received_on,
            correlation_id=correlation_id,
        )
    except UnreadableDocumentError as error:
        logger.info("intake_unreadable", error=type(error).__name__)
        return IntakeFailure(DocumentFailureReason.UNREADABLE, document_type)
    except ModelRequestError as error:
        if error.reason == BUDGET_EXCEEDED:
            logger.warning("intake_budget_exceeded")
            return IntakeFailure(DocumentFailureReason.MODELS_UNAVAILABLE, document_type)
        logger.info("intake_extraction_failed", error=type(error).__name__)
        return IntakeFailure(DocumentFailureReason.EXTRACTION_FAILED, document_type)
    except EXTRACTION_FAILURES as error:
        logger.info("intake_extraction_failed", error=type(error).__name__)
        return IntakeFailure(DocumentFailureReason.EXTRACTION_FAILED, document_type)


def _document_mime(mime: str) -> DocumentMime | None:
    """The stored type as one intake reads; uploads only store these (ADR-0015)."""
    for known in get_args(DocumentMime.__value__):
        if mime == known:
            return known  # type: ignore[no-any-return]
    return None
