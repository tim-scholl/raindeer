"""Metrics of the extraction eval (task 3.14): gates, counts, designs, latency and redaction."""

import copy
from dataclasses import replace

import pytest

from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.sources import PiiCategory
from raindeer.evals.extraction.metrics import (
    compute,
    latency_stats,
    pii_found,
    pii_redacted,
    redaction_rows,
)
from raindeer.evals.extraction.runner import (
    ClassificationRecord,
    EvalPath,
    ExtractionRecord,
    Records,
    TextRecord,
    TextSource,
    renderings,
)
from raindeer.evals.extraction.scoring import FieldResult, field_outcomes
from raindeer.evals.extraction.suite import Thresholds
from raindeer.evals.text_path import PdfCase
from raindeer.intake.classify import Classification
from raindeer.llm.aliases import Alias

CASES = {case.name: case for case in renderings()}
THRESHOLDS = Thresholds(
    classification_accuracy=0.95,
    critical_accuracy_pdf=0.95,
    critical_accuracy_scan=0.90,
    wrong_critical=0,
)


def _extraction(
    case: PdfCase, path: EvalPath, *, wrong_date: bool = False, seconds: float = 1.0
) -> ExtractionRecord:
    assert case.golden.extraction is not None
    answer = copy.deepcopy(case.golden.extraction)
    if wrong_date:
        answer["decision_date"] = "1999-01-01"
    outcomes = tuple(field_outcomes(case.golden, answer, ()))
    return ExtractionRecord(case, path, outcomes, None, seconds, "extract_kela_decision/v1")


def _classification(
    case: PdfCase, source: TextSource, *, right: bool = True, seconds: float = 0.5
) -> ClassificationRecord:
    golden = case.golden
    document_type = golden.type if right else DocumentType.INVOICE
    result = Classification(
        document_type, golden.draft, golden.expected_failure, Alias.SMALL, "classify", "v2"
    )
    return ClassificationRecord(case, source, result, None, seconds)


def _records(*, wrong_on: EvalPath | None = None, miss_on: TextSource | None = None) -> Records:
    """The decision as PDF and scan, right everywhere except where asked."""
    pdf, scan = CASES["aleksi-yleistuki"], CASES["aleksi-yleistuki.scan"]
    records = Records()
    records.classifications.append(
        _classification(pdf, "text_layer", right=miss_on != "text_layer")
    )
    for source in ("ocr_hosted", "ocr_vision"):
        records.classifications.append(_classification(scan, source, right=miss_on != source))
    records.extractions.append(_extraction(pdf, "text_layer", wrong_date=wrong_on == "text_layer"))
    for path in ("ocr_hosted", "ocr_vision", "vision_hosted", "vision_vision"):
        records.extractions.append(_extraction(scan, path, wrong_date=wrong_on == path))
    return records


def _gates(records: Records, default: EvalPath = "ocr_hosted") -> dict[str, bool | None]:
    metrics = compute(records, THRESHOLDS, default, timed=False, with_redaction=False)
    return {gate.name: gate.passed for gate in metrics.gates}


def test_every_gate_passes_on_right_answers() -> None:
    metrics = compute(_records(), THRESHOLDS, "ocr_hosted", timed=False, with_redaction=False)

    assert all(gate.passed for gate in metrics.gates)
    assert not metrics.failed
    assert metrics.findings == ()


def test_a_wrong_critical_value_on_the_default_path_fails_the_gate() -> None:
    gates = _gates(_records(wrong_on="ocr_hosted"))

    assert gates["wrong_critical"] is False


def test_a_wrong_critical_value_on_another_path_is_reported_not_gated() -> None:
    records = _records(wrong_on="vision_hosted")
    metrics = compute(records, THRESHOLDS, "ocr_hosted", timed=False, with_redaction=False)

    assert not metrics.failed
    assert metrics.paths["vision_hosted"].counts.critical.wrong == 1
    assert [(r, p, o.path) for r, p, o in metrics.findings] == [
        ("aleksi-yleistuki.scan", "vision_hosted", "decision_date")
    ]


def test_the_gates_follow_the_default_path() -> None:
    gates = _gates(_records(wrong_on="vision_hosted"), default="vision_hosted")

    assert gates["wrong_critical"] is False


def test_classification_is_gated_on_pdfs_and_the_default_ocr_text() -> None:
    assert _gates(_records(miss_on="ocr_vision"))["classification_accuracy"] is True
    assert _gates(_records(miss_on="ocr_hosted"))["classification_accuracy"] is False
    assert _gates(_records(miss_on="ocr_vision"), "ocr_vision")["classification_accuracy"] is False


def test_a_gate_the_run_did_not_cover_is_not_run() -> None:
    records = _records()
    records.extractions = [r for r in records.extractions if r.path == "text_layer"]

    gates = _gates(records)

    assert gates["critical_accuracy_scan"] is None
    assert gates["critical_accuracy_pdf"] is True


def test_the_designs_compare_only_the_documents_with_a_second_design() -> None:
    records = Records()
    for name in (
        "jari-incomes-register",
        "jari-incomes-register.restyled.scan",
        "aleksi-yleistuki",
    ):
        case = CASES[name]
        path: EvalPath = "ocr_hosted" if name.endswith(".scan") else "text_layer"
        records.extractions.append(_extraction(case, path))

    metrics = compute(records, THRESHOLDS, "ocr_hosted", timed=False, with_redaction=False)

    rows = [(row.document_id, row.design, list(row.by_path)) for row in metrics.designs]
    assert rows == [
        ("jari-incomes-register", "plain", ["text_layer"]),
        ("jari-incomes-register", "restyled", ["ocr_hosted"]),
    ]


def test_latency_uses_the_nearest_rank_for_p90() -> None:
    stats = latency_stats([float(n) for n in range(10, 0, -1)])

    assert (stats.count, stats.median, stats.p90, stats.max) == (10, 5.5, 9.0, 10.0)
    assert latency_stats([3.0]).p90 == 3.0


def test_end_to_end_latency_adds_ocr_classification_and_extraction() -> None:
    scan = CASES["aleksi-yleistuki.scan"]
    records = Records(
        texts=[TextRecord(scan, "ocr_hosted", ("text",), None, 4.0)],
        classifications=[_classification(scan, "ocr_hosted", seconds=0.5)],
        extractions=[_extraction(scan, "ocr_hosted", seconds=10.0)],
    )

    metrics = compute(records, THRESHOLDS, "ocr_hosted", timed=True, with_redaction=False)

    assert metrics.latency is not None
    assert metrics.latency["end to end ocr_hosted"].median == 14.5
    assert metrics.latency["ocr ocr_hosted"].median == 4.0


def test_replay_has_no_latency() -> None:
    assert compute(_records(), THRESHOLDS, "ocr_hosted", timed=False).latency is None


@pytest.mark.parametrize(
    ("value", "text", "found"),
    [
        ("Aleksi Niemelä", "Vuokralainen: ALEKSI  NIEMELÄ", True),
        ("Aleksi Niemelä", "Niemelä Aleksi, 140392-937D", True),
        ("Aleksi Niemelä", "Aleksi N.", False),
    ],
)
def test_a_name_is_found_as_written_or_surname_first(value: str, text: str, found: bool) -> None:
    assert pii_found(PiiCategory.NAME, value, text) is found


def test_a_name_with_a_word_left_is_not_redacted() -> None:
    assert pii_redacted(PiiCategory.NAME, "Aleksi Niemelä", "[NAME], [ADDRESS]")
    assert not pii_redacted(PiiCategory.NAME, "Aleksi Niemelä", "[NAME] Niemelä")
    # A word inside another word is not the name.
    assert pii_redacted(PiiCategory.NAME, "Aleksi Niemelä", "[NAME], Aleksanterinkatu")


def test_redaction_recall_counts_found_redacted_and_absent_identifiers() -> None:
    case = CASES["aleksi-rental-agreement"]
    hetu, other_hetu = case.golden.pii[PiiCategory.HETU]
    iban = case.golden.pii[PiiCategory.IBAN][0]
    # One identity code as written, the other misread; the IBAN as written.
    page = f"Vuokranantaja {hetu}\nVuokralainen {other_hetu[:-1]}X\nTili {iban}"
    record = TextRecord(case, "text_layer", (page,), None, 0.0)

    rows = {row.category: row for row in redaction_rows([record])}

    assert (rows[PiiCategory.HETU].found, rows[PiiCategory.HETU].redacted) == (1, 1)
    assert rows[PiiCategory.HETU].not_in_text == 1
    assert rows[PiiCategory.HETU].level == "identifiers"
    assert rows[PiiCategory.IBAN].recall == 1.0
    assert rows[PiiCategory.NAME].level == "full"
    assert rows[PiiCategory.NAME].found == 0


@pytest.mark.parametrize(
    ("path", "gate"),
    [("text_layer", "critical_accuracy_pdf"), ("ocr_hosted", "critical_accuracy_scan")],
)
def test_critical_accuracy_below_the_threshold_fails_its_gate(path: EvalPath, gate: str) -> None:
    records = _records()
    # The decision's fields left for review: not wrong, but not correct either.
    records.extractions = [
        replace(
            record,
            outcomes=tuple(
                replace(o, result=FieldResult.REVIEW, reasons=("not_in_text",))
                for o in record.outcomes
            ),
        )
        if record.path == path
        else record
        for record in records.extractions
    ]

    gates = _gates(records)

    assert gates[gate] is False
    assert gates["wrong_critical"] is True


def test_a_typed_failure_counts_against_the_scan_gate() -> None:
    records = _records()
    scan = CASES["aleksi-yleistuki.scan"]
    records.extractions = [r for r in records.extractions if r.path != "ocr_hosted"]
    outcomes = tuple(field_outcomes(scan.golden, None, ()))
    records.extractions.append(
        ExtractionRecord(scan, "ocr_hosted", outcomes, "StructuredOutputError", 1.0, None)
    )

    metrics = compute(records, THRESHOLDS, "ocr_hosted", timed=False, with_redaction=False)

    assert metrics.paths["ocr_hosted"].failed == 1
    assert {gate.name: gate.passed for gate in metrics.gates}["critical_accuracy_scan"] is False
    assert metrics.errors == (
        ("extract", "aleksi-yleistuki.scan", "ocr_hosted", "StructuredOutputError"),
    )
