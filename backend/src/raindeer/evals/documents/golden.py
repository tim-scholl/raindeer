"""Golden files for the extraction eval, derived from the sources (never edited by hand)."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.evals.documents.formatting import Language
from raindeer.evals.documents.sources import HardCase, PiiCategory, Source


class _Golden(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Renderings(_Golden):
    """File names under evals/fixtures/documents."""

    pdf: str
    scan: str
    # The second design with the same values (task 3.3d); register extracts only.
    restyled: str | None = None
    restyled_scan: str | None = None


class GoldenDocument(_Golden):
    id: str
    type: DocumentType | None
    persona: str
    language: Language
    received: date
    # Where intake should stop: None for the extracted types (ADR-0015, ADR-0016).
    expected_failure: DocumentFailureReason | None
    # An unsigned draft or an offer: classified, never extracted (ADR-0016, 2026-10-13).
    draft: bool
    hard_cases: tuple[HardCase, ...]
    renderings: Renderings
    pii: dict[PiiCategory, tuple[str, ...]]
    # The extraction model's JSON form; None when the type isn't extracted.
    extraction: dict[str, Any] | None


def renderings_of(document_id: str, restyled: bool = False) -> Renderings:
    if not restyled:
        return Renderings(pdf=f"{document_id}.pdf", scan=f"{document_id}.scan.pdf")
    return Renderings(
        pdf=f"{document_id}.pdf",
        scan=f"{document_id}.scan.pdf",
        restyled=f"{document_id}.restyled.pdf",
        restyled_scan=f"{document_id}.restyled.scan.pdf",
    )


def _expected_failure(
    document_type: DocumentType | None, draft: bool
) -> DocumentFailureReason | None:
    if draft:
        return DocumentFailureReason.UNSUPPORTED_TYPE
    if document_type is None:
        return DocumentFailureReason.NOT_RECOGNIZED
    if document_type not in EXTRACTION_MODELS:
        return DocumentFailureReason.UNSUPPORTED_TYPE
    return None


def golden_from_source(source: Source) -> GoldenDocument:
    extraction = source.extraction()
    return GoldenDocument(
        id=source.id,
        type=source.type,
        persona=source.persona,
        language=source.language,
        received=source.received,
        expected_failure=_expected_failure(source.type, source.draft),
        draft=source.draft,
        hard_cases=source.hard_cases,
        renderings=renderings_of(source.id, source.restyled),
        pii=source.pii(),
        extraction=extraction.model_dump(mode="json") if extraction is not None else None,
    )


def write_golden(golden: GoldenDocument, directory: Path) -> Path:
    path = directory / f"{golden.id}.json"
    content = json.dumps(golden.model_dump(mode="json"), indent=2, ensure_ascii=False)
    path.write_text(content + "\n", encoding="utf-8")
    return path


def load_golden(directory: Path) -> dict[str, GoldenDocument]:
    """Every golden document in the directory, by id."""
    documents = (
        GoldenDocument.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
    )
    return {document.id: document for document in documents}
