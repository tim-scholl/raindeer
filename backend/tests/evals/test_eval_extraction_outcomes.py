"""The recorded outcomes file of the extraction eval (task 3.14)."""

import json
from pathlib import Path

import pytest

from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.evals.extraction.outcomes import (
    outcome_key,
    outcomes_of,
    read_outcomes,
    write_outcomes,
)
from raindeer.evals.extraction.runner import ClassificationRecord, ExtractionRecord, renderings
from raindeer.evals.extraction.scoring import FieldOutcome, FieldResult
from raindeer.intake.classify import Classification
from raindeer.llm.aliases import Alias

CASES = {case.name: case for case in renderings()}
OFFER = CASES["iida-rental-offer.scan"]
DECISION = CASES["aleksi-yleistuki"]


def _classification() -> ClassificationRecord:
    result = Classification(
        DocumentType.RENTAL_AGREEMENT,
        True,
        DocumentFailureReason.UNSUPPORTED_TYPE,
        Alias.SMALL,
        "classify",
        "v2",
    )
    return ClassificationRecord(OFFER, "ocr_hosted", result, None, 0.4)


def _extraction() -> ExtractionRecord:
    outcomes = (
        FieldOutcome("decision_date", FieldResult.OK, True, "2026-05-08", "2026-05-08"),
        FieldOutcome("sent_date", FieldResult.REVIEW, True, None, None, ("missing",)),
    )
    return ExtractionRecord(DECISION, "text_layer", outcomes, None, 2.0, "extract_x/v1")


def test_outcomes_hold_answers_and_results_but_no_values() -> None:
    outcomes = outcomes_of([_classification(), _extraction()])

    assert outcomes == {
        "classify/ocr_hosted/iida-rental-offer.scan": {
            "type": "rental_agreement",
            "draft": True,
            "failure": "unsupported_type",
            "error": None,
        },
        "extract/text_layer/aleksi-yleistuki": {
            "error": None,
            "fields": {"sent_date": "review"},
        },
    }


def test_a_failed_call_keeps_its_error_type() -> None:
    record = ClassificationRecord(OFFER, "ocr_vision", None, "StructuredOutputError", 1.0)

    assert outcomes_of([record])[outcome_key(record)] == {
        "type": None,
        "draft": None,
        "failure": None,
        "error": "StructuredOutputError",
    }


def test_writing_merges_into_the_recorded_outcomes(tmp_path: Path) -> None:
    path = tmp_path / "outcomes.json"
    write_outcomes(path, {"extract/text_layer/b": {"error": None, "fields": {}}})
    write_outcomes(path, {"classify/text_layer/a": {"type": "other"}})

    assert list(read_outcomes(path)) == ["classify/text_layer/a", "extract/text_layer/b"]
    assert not (tmp_path / "outcomes.json.tmp").exists()


def test_no_file_reads_as_no_outcomes(tmp_path: Path) -> None:
    assert read_outcomes(tmp_path / "outcomes.json") == {}


def test_an_unknown_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "outcomes.json"
    path.write_text(json.dumps({"format": 99, "outcomes": {}}), encoding="utf-8")

    with pytest.raises(ValueError, match="unknown format"):
        read_outcomes(path)
