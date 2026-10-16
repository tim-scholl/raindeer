"""The student persona of the reference set (task 3.3b): templates for documents outside the
catalog (tax cards, employment contracts), offers with an unsigned draft attached, and a
persona whose payslips and Incomes Register extract agree.
"""

import re
from datetime import date
from typing import Any

import pytest

from raindeer.domain.extraction.incomes_register_extract import (
    IncomesRegisterExtraction,
    IncomeType,
)
from raindeer.domain.extraction.payslip import PayslipExtraction
from raindeer.domain.kinds import DocumentType
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.evals.documents.formatting import format_date
from raindeer.evals.documents.golden import golden_from_source
from raindeer.evals.documents.layout import DRAFT_NOTE
from raindeer.evals.documents.paths import FIXTURES_DIR, SOURCES_DIR
from raindeer.evals.documents.sources import Source, SourceError, Template, load_sources
from raindeer.evals.documents.text import page_texts


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def sources() -> list[Source]:
    return load_sources(SOURCES_DIR)


@pytest.fixture(scope="module")
def pages(sources: list[Source]) -> dict[str, list[str]]:
    return {s.id: page_texts((FIXTURES_DIR / f"{s.id}.pdf").read_bytes()) for s in sources}


def _with_template(sources: list[Source], template: Template) -> list[Source]:
    found = [s for s in sources if s.template is template]
    assert found, template
    return found


# --- Source rules ----------------------------------------------------------------------------


def _raw(**changes: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "id": "x-tax-card",
        "type": None,
        "persona": "x",
        "language": "fi",
        "received": "2026-01-01",
        "parties": {"person": {"name": "Testi Henkilö"}},
        "layout": {},
        "template": "tax_card",
        "sha256": "0" * 64,
    }
    return raw | changes


def test_a_valid_template_source_reads() -> None:
    assert Source.model_validate(_raw()).template is Template.TAX_CARD


def _values_of(source_id: str) -> dict[str, Any] | None:
    """Valid golden values, so a case fails on the template rule, not on the values."""
    return Source.read(SOURCES_DIR / f"{source_id}.yaml").values


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        # A catalog type has its own renderer.
        (
            {"type": "payslip", "values": _values_of("iida-payslip-2026-04")},
            "a template renders a document of no catalog type",
        ),
        # An offer always carries a draft, and only an offer is a draft.
        ({"template": "offer"}, "an offer carries a draft"),
        ({"draft": True}, "an offer carries a draft"),
        ({"template": None, "draft": True}, "an offer carries a draft"),
        # A draft is a lease or a contract.
        (
            {
                "template": "offer",
                "draft": True,
                "type": "invoice",
                "values": _values_of("aleksi-dental-invoice"),
            },
            "a draft is a lease",
        ),
    ],
)
def test_templates_and_drafts_must_fit_the_type(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Source.model_validate(_raw(**changes))


def test_a_draft_has_no_extraction(sources: list[Source]) -> None:
    drafts = [s for s in sources if s.draft]
    assert drafts
    for source in drafts:
        assert source.template is Template.OFFER, source.id
        assert source.extraction() is None, source.id
        with pytest.raises(SourceError):
            source.extraction_dict()
        golden = golden_from_source(source)
        assert golden.draft, source.id
        assert golden.expected_failure is DocumentFailureReason.UNSUPPORTED_TYPE, source.id
        assert golden.extraction is None, source.id


def test_tax_cards_and_contracts_are_not_recognized(sources: list[Source]) -> None:
    for template in (Template.TAX_CARD, Template.EMPLOYMENT_CONTRACT):
        for source in _with_template(sources, template):
            assert source.type is None and not source.draft, source.id
            golden = golden_from_source(source)
            assert golden.expected_failure is DocumentFailureReason.NOT_RECOGNIZED, source.id


# --- Renderings ------------------------------------------------------------------------------


def test_an_offer_carries_its_unsigned_draft_on_the_next_page(
    sources: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in _with_template(sources, Template.OFFER):
        offer, *draft = pages[source.id]
        assert draft, source.id
        assert _squeeze(DRAFT_NOTE) not in _squeeze(offer), source.id
        draft_text = _squeeze(" ".join(draft))
        assert _squeeze(DRAFT_NOTE) in draft_text, source.id
        assert "Allekirjoitukset" in draft_text, source.id
        # Unsigned: the place without a date.
        place = source.layout["draft"]["signed_place"]
        assert _squeeze(f"{place} ____________") in draft_text, source.id


def test_a_tax_card_has_a_page_for_the_employer(
    sources: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in _with_template(sources, Template.TAX_CARD):
        card, employer = pages[source.id]
        person = source.party("person")
        assert "VEROKORTTI PALKANMAKSAJALLE" in employer, source.id
        assert person.hetu is not None
        assert person.hetu in card and person.hetu in employer, source.id
        # The employer's page holds the rates, not the person's address.
        assert person.street is not None and person.street not in employer, source.id


def test_a_signed_contract_names_both_sides(
    sources: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in _with_template(sources, Template.EMPLOYMENT_CONTRACT):
        text = " ".join(pages[source.id])
        assert _squeeze(DRAFT_NOTE) not in _squeeze(text), source.id
        signed = date.fromisoformat(str(source.layout["signed"]))
        assert f"{source.layout['signed_place']} {format_date(signed, 'fi')}" in text, source.id
        for role in ("employer", "employee", "signatory"):
            assert source.party(role).name in text, (source.id, role)


# --- Persona consistency ---------------------------------------------------------------------


def test_payslips_agree_with_their_persona_extract(sources: list[Source]) -> None:
    """A payslip paid within an extract's period is one of its wage entries (task 3.13 relies
    on wages that agree)."""
    extracts = {
        s.persona: IncomesRegisterExtraction.model_validate(s.values)
        for s in sources
        if s.type is DocumentType.INCOMES_REGISTER_EXTRACT
    }
    checked = 0
    for source in sources:
        if source.type is not DocumentType.PAYSLIP or source.persona not in extracts:
            continue
        payslip = PayslipExtraction.model_validate(source.values)
        extract = extracts[source.persona]
        period = extract.reporting_period
        assert period is not None and period.start is not None and period.end is not None
        assert payslip.payment_date is not None
        if not period.start <= payslip.payment_date <= period.end:
            continue
        entries = [
            (e.payer, e.gross)
            for e in extract.entries
            if e.income_type is IncomeType.WAGES and e.payment_date == payslip.payment_date
        ]
        assert (payslip.employer, payslip.gross) in entries, source.id
        checked += 1
    assert checked >= 2


def test_the_student_extract_holds_the_reference_totals(sources: list[Source]) -> None:
    # student-demo-2 README: wages 6 400 + 12 000 = 18 400 €, benefits 2 876,90 €.
    (source,) = (
        s
        for s in sources
        if s.persona == "iida" and s.type is DocumentType.INCOMES_REGISTER_EXTRACT
    )
    extract = IncomesRegisterExtraction.model_validate(source.values)
    totals = {kind: 0 for kind in IncomeType}
    payers: set[str | None] = set()
    for entry in extract.entries:
        assert entry.income_type is not None and entry.gross is not None
        totals[entry.income_type] += entry.gross.cents
        if entry.income_type is IncomeType.WAGES:
            payers.add(entry.payer)
    assert totals[IncomeType.WAGES] == 1_840_000
    assert totals[IncomeType.BENEFIT] == 287_690
    assert len(payers) == 2
