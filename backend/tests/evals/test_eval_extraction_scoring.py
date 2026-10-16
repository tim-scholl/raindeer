"""Field and classification scoring of the extraction eval (task 3.14), on a golden decision."""

import copy
from typing import Any

import pytest

from raindeer.domain.kinds import DocumentType
from raindeer.domain.models import FieldIssue
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.extraction.scoring import (
    FieldOutcome,
    FieldResult,
    classification_matches,
    field_outcomes,
    field_pattern,
)
from raindeer.intake.classify import Classification
from raindeer.llm.aliases import Alias

GOLDEN = load_golden(GOLDEN_DIR)
# A Kela decision with one period, a null `sent_date` and a null `period.end`.
DECISION = GOLDEN["aleksi-yleistuki"]


def _answer() -> dict[str, Any]:
    assert DECISION.extraction is not None
    return copy.deepcopy(DECISION.extraction)


def _by_path(outcomes: list[FieldOutcome]) -> dict[str, FieldOutcome]:
    return {outcome.path: outcome for outcome in outcomes}


def test_the_golden_answer_is_correct_in_every_field() -> None:
    outcomes = field_outcomes(DECISION, _answer(), ())

    assert outcomes
    assert {outcome.result for outcome in outcomes} == {FieldResult.OK}
    assert all(outcome.correct for outcome in outcomes)


def test_paths_are_indexed_leaves_and_carry_the_critical_flag() -> None:
    outcomes = _by_path(field_outcomes(DECISION, _answer(), ()))

    assert outcomes["decision_date"].critical
    assert outcomes["appeal.recipient"].critical
    assert outcomes["periods[0].amount"].critical
    assert not outcomes["legal_basis"].critical
    assert "appeal" not in outcomes
    assert "periods" not in outcomes


def test_a_different_value_that_was_proposed_is_wrong() -> None:
    answer = _answer()
    answer["decision_date"] = "2026-05-09"

    outcome = _by_path(field_outcomes(DECISION, answer, ()))["decision_date"]

    assert outcome.result is FieldResult.WRONG
    assert not outcome.correct
    assert (outcome.expected, outcome.got) == ("2026-05-08", "2026-05-09")


def test_a_value_where_the_document_has_none_is_wrong() -> None:
    answer = _answer()
    answer["sent_date"] = "2026-05-08"

    assert _by_path(field_outcomes(DECISION, answer, ()))["sent_date"].result is FieldResult.WRONG


def test_a_value_left_out_without_a_flag_is_missing() -> None:
    answer = _answer()
    answer["appeal"]["recipient"] = None

    outcome = _by_path(field_outcomes(DECISION, answer, ()))["appeal.recipient"]

    assert outcome.result is FieldResult.MISSING
    assert not outcome.correct


def test_a_flagged_field_needs_review_and_is_not_correct() -> None:
    answer = _answer()
    # Validation sets a failed field to null.
    answer["decision_date"] = None
    issues = (FieldIssue(field="decision_date", reason="not_in_text"),)

    outcome = _by_path(field_outcomes(DECISION, answer, issues))["decision_date"]

    assert outcome.result is FieldResult.REVIEW
    assert not outcome.correct
    assert outcome.reasons == ("not_in_text",)


def test_a_flagged_null_the_document_lacks_is_a_correct_null() -> None:
    issues = (FieldIssue(field="sent_date", reason="missing"),)

    outcome = _by_path(field_outcomes(DECISION, _answer(), issues))["sent_date"]

    assert outcome.result is FieldResult.REVIEW
    assert outcome.correct_null
    assert outcome.correct


def test_a_null_flagged_for_a_value_grounding_caught_is_not_a_correct_null() -> None:
    # The model put a value where the document has none; validation nulled it.
    issues = (FieldIssue(field="sent_date", reason="not_in_text"),)

    outcome = _by_path(field_outcomes(DECISION, _answer(), issues))["sent_date"]

    assert outcome.result is FieldResult.REVIEW
    assert not outcome.correct_null
    assert not outcome.correct


def test_a_period_left_out_is_missing_in_each_of_its_fields() -> None:
    answer = _answer()
    answer["periods"] = []

    outcomes = _by_path(field_outcomes(DECISION, answer, ()))

    assert outcomes["periods[0].period"].result is FieldResult.MISSING
    assert outcomes["periods[0].amount"].result is FieldResult.MISSING
    # The golden period has no income basis: nothing to miss.
    assert outcomes["periods[0].income_basis_monthly"].result is FieldResult.OK


def test_an_invented_period_is_wrong_in_each_field_it_fills() -> None:
    answer = _answer()
    answer["periods"].append(copy.deepcopy(answer["periods"][0]))

    outcomes = _by_path(field_outcomes(DECISION, answer, ()))

    assert outcomes["periods[1].amount"].result is FieldResult.WRONG
    assert outcomes["periods[1].income_basis_monthly"].result is FieldResult.OK


def test_a_failed_extraction_misses_every_value_the_document_has() -> None:
    outcomes = field_outcomes(DECISION, None, ())

    results = {outcome.path: outcome.result for outcome in outcomes}
    assert results["decision_date"] is FieldResult.MISSING
    assert results["periods[0].amount"] is FieldResult.MISSING
    assert results["sent_date"] is FieldResult.OK
    assert FieldResult.WRONG not in results.values()


def test_a_document_that_is_not_extracted_has_no_field_outcomes() -> None:
    letter = GOLDEN["aleksi-employment-services-letter"]

    with pytest.raises(ValueError, match="no golden extraction"):
        field_outcomes(letter, {}, ())


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("decision_date", "decision_date"),
        ("periods[0].amount", "periods[].amount"),
        ("entries[12].earning_period", "entries[].earning_period"),
    ],
)
def test_field_patterns_drop_the_indices(path: str, pattern: str) -> None:
    assert field_pattern(path) == pattern


def _classification(
    document_type: DocumentType | None, draft: bool, failure: DocumentFailureReason | None
) -> Classification:
    return Classification(document_type, draft, failure, Alias.SMALL, "classify", "v2")


def _golden(document_id: str) -> GoldenDocument:
    return GOLDEN[document_id]


def test_classification_matches_type_draft_flag_and_failure() -> None:
    offer = _golden("iida-rental-offer")
    right = _classification(
        DocumentType.RENTAL_AGREEMENT, True, DocumentFailureReason.UNSUPPORTED_TYPE
    )
    not_draft = _classification(DocumentType.RENTAL_AGREEMENT, False, None)

    assert classification_matches(offer, right)
    assert not classification_matches(offer, not_draft)
    assert not classification_matches(offer, None)
