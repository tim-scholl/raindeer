"""Synthetic test documents (task 3.3): deterministic renderings, golden files from the sources.

The committed renderings under evals/fixtures/documents are what the cassettes of later tasks
were recorded against, so these tests check them against the sources rather than regenerating
them in place. Scans are compared only within one machine's runs: JPEG bytes may differ between
platforms' libjpeg builds.
"""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.extraction.payslip import PayslipExtraction
from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import format_amount, format_date, format_money
from raindeer.evals.documents.generate import MANIFEST_NAME, generate
from raindeer.evals.documents.golden import GoldenDocument, golden_from_source, load_golden
from raindeer.evals.documents.identifiers import (
    is_test_hetu,
    is_valid_iban,
    passes_finnish_account_check,
)
from raindeer.evals.documents.layout import FOOTER
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, SOURCES_DIR
from raindeer.evals.documents.scan import SCAN_PARAMETERS
from raindeer.evals.documents.sources import HardCase, PiiCategory, Source, load_sources
from raindeer.evals.documents.text import page_texts
from raindeer.intake.catalog import load_document_specs

OUT_OF_SCOPE = {DocumentType.EMPLOYMENT_SERVICES_LETTER, DocumentType.RECEIPT}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_hashes(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): _sha256(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _squeeze(text: str) -> str:
    """Text without whitespace, so values split over lines or cells still match."""
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def sources() -> list[Source]:
    return load_sources(SOURCES_DIR)


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("documents-a")
    generate(SOURCES_DIR, root / "fixtures", root / "golden")
    yield root


@pytest.fixture(scope="module")
def pdf_texts(sources: list[Source]) -> dict[str, list[str]]:
    return {s.id: page_texts((FIXTURES_DIR / f"{s.id}.pdf").read_bytes()) for s in sources}


# --- Determinism and committed files ---------------------------------------------------------


def test_generator_is_deterministic(generated: Path, tmp_path: Path) -> None:
    generate(SOURCES_DIR, tmp_path / "fixtures", tmp_path / "golden")
    assert _tree_hashes(tmp_path) == _tree_hashes(generated)


def test_committed_renderings_match_their_sources(sources: list[Source], generated: Path) -> None:
    manifest = json.loads((FIXTURES_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    # Committed scans aren't regenerated here, so a change to scan.py shows up through these.
    assert manifest["scan"] == SCAN_PARAMETERS, "scan parameters changed: run `just documents`"
    documents = manifest["documents"]
    assert set(documents) == {s.id for s in sources}
    for source in sources:
        entry = documents[source.id]
        assert entry["source_sha256"] == source.sha256, f"{source.id}: run `just documents`"
        for rendering in ("pdf", "scan"):
            committed = FIXTURES_DIR / entry[rendering]["file"]
            assert _sha256(committed) == entry[rendering]["sha256"], committed.name
        # reportlab is pure Python and the streams are uncompressed: the same bytes everywhere.
        fresh = generated / "fixtures" / f"{source.id}.pdf"
        assert _sha256(fresh) == entry["pdf"]["sha256"], f"{source.id}: run `just documents`"


def test_committed_golden_files_are_derived_from_the_sources(
    sources: list[Source], generated: Path
) -> None:
    assert _tree_hashes(GOLDEN_DIR) == _tree_hashes(generated / "golden")
    golden = load_golden(GOLDEN_DIR)
    assert set(golden) == {s.id for s in sources}
    for source in sources:
        assert golden[source.id] == golden_from_source(source)


def test_source_ids_match_file_names() -> None:
    for path in SOURCES_DIR.glob("*.yaml"):
        assert path.stem == Source.read(path).id


# --- Golden files ----------------------------------------------------------------------------


def test_golden_extractions_validate_against_their_models() -> None:
    for golden in load_golden(GOLDEN_DIR).values():
        if golden.type in EXTRACTION_MODELS and not golden.draft:
            assert golden.extraction is not None, golden.id
            assert golden.expected_failure is None, golden.id
            EXTRACTION_MODELS[golden.type].model_validate(golden.extraction)
        else:
            assert golden.extraction is None, golden.id
            assert golden.expected_failure is not None, golden.id


def test_out_of_scope_documents_expect_their_failure_reason() -> None:
    for golden in load_golden(GOLDEN_DIR).values():
        # Drafts and offers end unsupported_type whatever their type (ADR-0016, 2026-10-13).
        if golden.draft:
            assert golden.expected_failure is DocumentFailureReason.UNSUPPORTED_TYPE
            assert golden.extraction is None, golden.id
        elif golden.type is None:
            assert golden.expected_failure is DocumentFailureReason.NOT_RECOGNIZED
        elif golden.type in OUT_OF_SCOPE:
            assert golden.expected_failure is DocumentFailureReason.UNSUPPORTED_TYPE


def test_the_set_covers_the_task(sources: list[Source]) -> None:
    # 3.3's 15-20 documents plus the student persona of task 3.3b.
    assert 15 <= len(sources) <= 30
    types = Counter(s.type for s in sources if not s.draft)
    for document_type in EXTRACTION_MODELS:
        assert types[document_type] >= 2, document_type
    for document_type in OUT_OF_SCOPE:
        assert types[document_type] == 1, document_type
    # One unrelated document; tax cards and contracts (templates) are not recognized too.
    assert sum(1 for s in sources if s.type is None and s.template is None) == 1
    assert types[None] >= 1
    # A draft lease and a draft contract, the latter of no catalog type.
    assert {s.type for s in sources if s.draft} == {DocumentType.RENTAL_AGREEMENT, None}
    assert {s.language for s in sources} == {"fi", "sv"}
    assert set(HardCase) <= {case for s in sources for case in s.hard_cases}


def test_spec_golden_cases_list_the_golden_files_of_their_type() -> None:
    golden = load_golden(GOLDEN_DIR).values()
    for document_type, spec in load_document_specs().items():
        expected = sorted(g.id for g in golden if g.type is document_type and not g.draft)
        assert list(spec.golden_cases) == expected, document_type


# --- PII -------------------------------------------------------------------------------------


def test_every_source_places_pii(sources: list[Source]) -> None:
    for source in sources:
        pii = source.pii()
        assert pii[PiiCategory.NAME], source.id
    placed = {category for s in sources for category, values in s.pii().items() if values}
    assert placed == set(PiiCategory)


def test_identity_codes_are_in_the_test_range_and_ibans_check(sources: list[Source]) -> None:
    for source in sources:
        pii = source.pii()
        for hetu in pii[PiiCategory.HETU]:
            assert is_test_hetu(hetu), (source.id, hetu)
        for iban in pii[PiiCategory.IBAN]:
            assert is_valid_iban(iban), (source.id, iban)
            # Fails the national check digit, so it shouldn't be a real account.
            assert not passes_finnish_account_check(iban), (source.id, iban)
        for email in pii[PiiCategory.EMAIL]:
            assert email.endswith(("@example.com", "@example.org", "@example.net")), email


def test_every_pii_value_is_in_the_pdf_text_layer(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    for source in sources:
        text = " ".join(pdf_texts[source.id])
        for category, values in source.pii().items():
            for value in values:
                assert value in text, (source.id, category, value)


_PII_PATTERNS = {
    PiiCategory.HETU: re.compile(r"\b\d{6}[-+A-FU-Y]\d{3}[0-9A-Y]\b"),
    PiiCategory.IBAN: re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b"),
    PiiCategory.EMAIL: re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    # Finnish numbers as the documents print them: 040 912 3456, 03 919 2000.
    PiiCategory.PHONE: re.compile(r"\b0\d{1,2} \d{3} \d{4}\b"),
}


def test_no_identifier_is_printed_without_being_listed(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    # Redaction recall is measured against the listed PII (ADR-0017), so free layout text must
    # not carry identifiers the list doesn't know.
    for source in sources:
        text = " ".join(pdf_texts[source.id])
        pii = source.pii()
        for category, pattern in _PII_PATTERNS.items():
            for found in pattern.findall(text):
                assert found in pii[category], (source.id, category, found)


# --- TEST mark and scans ---------------------------------------------------------------------


def test_every_pdf_page_carries_the_test_mark(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    # The footer, not any "TEST": identifiers in the body are TEST-prefixed too.
    for source in sources:
        pages = pdf_texts[source.id]
        assert pages, source.id
        for number, text in enumerate(pages, start=1):
            assert FOOTER[source.language].format(page=number) in text, (source.id, number)


def test_every_scan_page_comes_from_a_marked_pdf_page(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    # A scan has no text layer, so its mark is checked by its source: one image per PDF page.
    for source in sources:
        scan = page_texts((FIXTURES_DIR / f"{source.id}.scan.pdf").read_bytes())
        assert len(scan) == len(pdf_texts[source.id]), source.id
        assert all(not text.strip() for text in scan), source.id


# --- Golden values in the rendering ----------------------------------------------------------


def _printed_forms(value: Any, language: str, bare_amounts: bool = False) -> list[str]:
    """How a golden leaf value appears in the rendering; codes are checked by their terms.
    `bare_amounts`: the document prints amounts without the euro sign (the Incomes Register
    template, task 3.3c)."""
    if isinstance(value, Money):
        return [format_amount(value) if bare_amounts else format_money(value, language)]
    if isinstance(value, ExtractedPeriod):
        return [format_date(d, language) for d in (value.start, value.end) if d is not None]
    if isinstance(value, date):
        return [format_date(value, language)]
    if isinstance(value, StrEnum):
        return []
    if isinstance(value, int):
        return [str(value)]
    if isinstance(value, str):
        return [value]
    return []


def _leaves(model: BaseModel) -> Iterator[tuple[str, Any]]:
    for name in type(model).model_fields:
        value = getattr(model, name)
        if isinstance(value, ExtractedPeriod | Money):
            yield name, value
        elif isinstance(value, BaseModel):
            for path, leaf in _leaves(value):
                yield f"{name}.{path}", leaf
        elif isinstance(value, tuple):
            for item in value:
                if isinstance(item, BaseModel):
                    for path, leaf in _leaves(item):
                        yield f"{name}[].{path}", leaf
                else:
                    yield name, item
        elif value is not None:
            yield name, value


def test_every_golden_value_is_printed(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    for source in sources:
        extraction = source.extraction()
        if extraction is None:
            continue
        text = _squeeze(" ".join(pdf_texts[source.id]))
        bare = source.type is DocumentType.INCOMES_REGISTER_EXTRACT
        for path, value in _leaves(extraction):
            for form in _printed_forms(value, source.language, bare):
                assert _squeeze(form) in text, (source.id, path, form)


def test_every_golden_code_has_a_grounding_term_in_the_text(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    specs = load_document_specs()
    for source in sources:
        extraction = source.extraction()
        if extraction is None or source.type is None:
            continue
        flat = specs[source.type].flat_fields()
        text = " ".join(pdf_texts[source.id]).casefold()
        for path, value in _leaves(extraction):
            if not isinstance(value, StrEnum) or value == "other":
                continue
            codes = flat[path].codes
            assert codes is not None, (source.id, path)
            terms = codes[value]
            assert any(t.casefold() in text for t in terms), (source.id, path, value)


# --- Hard cases ------------------------------------------------------------------------------


def _tagged(sources: list[Source], case: HardCase) -> list[Source]:
    tagged = [s for s in sources if case in s.hard_cases]
    assert tagged, case
    return tagged


def test_hard_cases_are_what_they_claim(
    sources: list[Source], pdf_texts: dict[str, list[str]]
) -> None:
    for source in _tagged(sources, HardCase.TWO_PERIODS):
        assert len(source.extraction_dict()["periods"]) == 2, source.id
    for source in _tagged(sources, HardCase.MISSING_SENT_DATE):
        assert source.extraction_dict()["sent_date"] is None, source.id
    for source in _tagged(sources, HardCase.NET_MISPRINT):
        payslip = PayslipExtraction.model_validate(source.extraction_dict())
        assert payslip.gross is not None and payslip.net is not None
        deducted = sum(d.amount.cents for d in payslip.deductions if d.amount is not None)
        assert payslip.net.cents != payslip.gross.cents - deducted, source.id
    for source in _tagged(sources, HardCase.AMOUNT_LINE_BREAK):
        amount = Money.model_validate(source.extraction_dict()["amount_due"])
        printed = format_money(amount, source.language)
        text = " ".join(pdf_texts[source.id])
        assert printed not in text, source.id
        assert _squeeze(printed) in _squeeze(text), source.id


def test_other_payslips_add_up(sources: list[Source]) -> None:
    for source in sources:
        if source.type is not DocumentType.PAYSLIP or HardCase.NET_MISPRINT in source.hard_cases:
            continue
        payslip = PayslipExtraction.model_validate(source.extraction_dict())
        assert payslip.gross is not None and payslip.net is not None
        deducted = sum(d.amount.cents for d in payslip.deductions if d.amount is not None)
        assert payslip.net.cents == payslip.gross.cents - deducted, source.id


def test_golden_document_round_trips() -> None:
    for golden in load_golden(GOLDEN_DIR).values():
        assert GoldenDocument.model_validate_json(golden.model_dump_json()) == golden
