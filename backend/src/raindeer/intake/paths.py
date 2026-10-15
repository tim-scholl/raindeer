"""The path a parsed document takes to its text and to its extraction (ADR-0015, ADR-0016).

- Every page has a text layer: the text layer is the text, and extraction reads it.
- Otherwise the image pages go to the configured `OcrProvider` (`RAINDEER_INTAKE_OCR`) and their
  OCR text takes their place among the text-layer pages. Classification always reads this text
  (ADR-0016, amendment 2026-10-15). Extraction then follows `RAINDEER_INTAKE_IMAGE_PATH`:
  - `ocr`: the text extraction reads the text (parse path `ocr_hosted` or `ocr_vision`);
  - `vision`: the vision alias reads every page image and its answer is grounded on the text
    (parse path `vision`).

Rendering is CPU bound and runs off the event loop (`intake.parsing`). Model and OCR errors
pass through to the intake job (task 3.11).
"""

import asyncio
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from raindeer.config import IntakeImagePath, IntakeOcr
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.intake.extract import TextExtraction, extract, extract_vision
from raindeer.intake.ocr import OcrProvider
from raindeer.intake.parsing import ParsedDocument, page_images
from raindeer.llm.client import LlmClient

OCR_PARSE_PATHS: Final[dict[IntakeOcr, ParsePath]] = {
    "hosted": ParsePath.OCR_HOSTED,
    "vision": ParsePath.OCR_VISION,
}


@dataclass(frozen=True, slots=True)
class DocumentText:
    # One text per page, in page order: the text layer, or OCR text for an image page.
    pages: tuple[str, ...] = field(repr=False)
    # `text_layer`, or the OCR provider's path when any page went to OCR.
    parse_path: ParsePath


async def read_text(
    data: bytes,
    document: ParsedDocument,
    ocr: OcrProvider,
    *,
    correlation_id: str | None = None,
) -> DocumentText:
    """The text of every page; only the image pages are rendered and sent to OCR."""
    texts = [page.text for page in document.pages]
    image_pages = document.image_pages
    if not image_pages:
        return DocumentText(tuple(texts), ParsePath.TEXT_LAYER)
    images = await asyncio.to_thread(page_images, data, document.mime, image_pages)
    ocr_texts = await ocr.transcribe(images, correlation_id=correlation_id)
    for index, text in zip(image_pages, ocr_texts, strict=True):
        texts[index] = text
    return DocumentText(tuple(texts), OCR_PARSE_PATHS[ocr.name])


async def extract_document(
    client: LlmClient,
    document_type: DocumentType,
    data: bytes,
    document: ParsedDocument,
    text: DocumentText,
    image_path: IntakeImagePath,
    *,
    received_on: date,
    correlation_id: str | None = None,
) -> TextExtraction:
    """Extract the document on its path; `text` is what `read_text` returned for it."""
    if image_path == "vision" and text.parse_path is not ParsePath.TEXT_LAYER:
        indices = [page.index for page in document.pages]
        images = await asyncio.to_thread(page_images, data, document.mime, indices)
        return await extract_vision(
            client,
            document_type,
            images,
            text.pages,
            received_on=received_on,
            correlation_id=correlation_id,
        )
    return await extract(
        client,
        document_type,
        text.pages,
        text.parse_path,
        received_on=received_on,
        correlation_id=correlation_id,
    )
