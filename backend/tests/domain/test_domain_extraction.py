"""Extraction output models: one per extracted document type, values only (ADR-0016)."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.extraction.payslip import PayslipExtraction
from raindeer.domain.kinds import DocumentType
from raindeer.domain.values import Money

SAMPLES = Path(__file__).resolve().parents[1] / "intake" / "samples"
EXTRACTED_TYPES = {
    DocumentType.KELA_DECISION,
    DocumentType.INCOMES_REGISTER_EXTRACT,
    DocumentType.PAYSLIP,
    DocumentType.RENTAL_AGREEMENT,
    DocumentType.INVOICE,
}


def _sample(document_type: DocumentType) -> dict[str, Any]:
    loaded = json.loads((SAMPLES / f"{document_type}.json").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_the_five_extracted_types_have_a_model() -> None:
    # Employment services letters and receipts are classified, not extracted (ADR-0016).
    assert set(EXTRACTION_MODELS) == EXTRACTED_TYPES


@pytest.mark.parametrize("document_type", sorted(EXTRACTED_TYPES))
def test_sample_parses_from_json_and_round_trips(document_type: DocumentType) -> None:
    model = EXTRACTION_MODELS[document_type]
    raw = (SAMPLES / f"{document_type}.json").read_text(encoding="utf-8")
    parsed = model.model_validate_json(raw)
    assert model.model_validate_json(parsed.model_dump_json()) == parsed


@pytest.mark.parametrize("document_type", sorted(EXTRACTED_TYPES))
def test_unknown_keys_are_refused(document_type: DocumentType) -> None:
    with pytest.raises(ValidationError):
        EXTRACTION_MODELS[document_type].model_validate(
            {**_sample(document_type), "confidence": 0.9}
        )


@pytest.mark.parametrize("document_type", sorted(EXTRACTED_TYPES))
def test_every_field_must_be_answered(document_type: DocumentType) -> None:
    # Required but nullable: the model says null for a value the document lacks.
    model = EXTRACTION_MODELS[document_type]
    for name in model.model_fields:
        payload = {k: v for k, v in _sample(document_type).items() if k != name}
        with pytest.raises(ValidationError):
            model.model_validate(payload)


def test_amounts_are_integer_cents() -> None:
    payload = _sample(DocumentType.PAYSLIP)
    with pytest.raises(ValidationError):
        PayslipExtraction.model_validate({**payload, "gross": {"cents": 1200.5}})
    with pytest.raises(ValidationError):
        PayslipExtraction.model_validate({**payload, "gross": {"cents": "1200"}})
    parsed = PayslipExtraction.model_validate(payload)
    assert parsed.gross == Money(cents=120000)


def test_a_decision_holds_several_periods_with_their_amounts() -> None:
    parsed = KelaDecisionExtraction.model_validate(_sample(DocumentType.KELA_DECISION))
    assert [row.amount for row in parsed.periods] == [Money(cents=41230), Money(cents=28815)]
    # An open-ended period has no end.
    assert parsed.periods[1].period == ExtractedPeriod(start=date(2026, 10, 1), end=None)


def test_a_period_ending_before_it_starts_still_parses() -> None:
    # Order is the `period_order` rule's job: one field needs review, the answer stays valid.
    period = ExtractedPeriod.model_validate({"start": "2026-09-30", "end": "2026-09-01"})
    assert period.end is not None and period.start is not None
    assert period.end < period.start


def test_models_are_frozen() -> None:
    parsed = PayslipExtraction.model_validate(_sample(DocumentType.PAYSLIP))
    with pytest.raises(ValidationError):
        parsed.gross = None  # type: ignore[misc]
