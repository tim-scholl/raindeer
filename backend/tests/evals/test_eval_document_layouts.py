"""Golden document layouts after the co-developer's reference set (task 3.3a).

The 3.3 tests in test_eval_documents.py stay as they are; these add the reference blocks, the
deduction rates the owner confirmed and the hard cases the restyle brings in.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

import pytest

from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.extraction.payslip import DeductionKind, PayslipExtraction
from raindeer.domain.extraction.rental_agreement import RentalAgreementExtraction
from raindeer.domain.kinds import AppealType, BenefitCode, DocumentType
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import EN_DASH, format_date, format_money
from raindeer.evals.documents.paths import FIXTURES_DIR, SOURCES_DIR
from raindeer.evals.documents.renderers.kela_decision import KelaDecisionLayout
from raindeer.evals.documents.renderers.payslip import PayslipLayout
from raindeer.evals.documents.renderers.rental_agreement import RentalAgreementLayout
from raindeer.evals.documents.sources import HardCase, Source, load_sources
from raindeer.evals.documents.text import page_texts

# Employee rates for 2026: TyEL confirmed by the co-developer, the daily allowance fee from
# their README (owner, 2026-10-13); unemployment insurance is 3.3's illustrative rate. None is
# checked against a primary source.
RATES = {
    DeductionKind.PENSION: Decimal("7.30"),
    DeductionKind.UNEMPLOYMENT_INSURANCE: Decimal("0.89"),
    DeductionKind.HEALTH_INSURANCE: Decimal("0.88"),
}


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def sources() -> list[Source]:
    return load_sources(SOURCES_DIR)


@pytest.fixture(scope="module")
def texts(sources: list[Source]) -> dict[str, str]:
    """The whole PDF text layer per source, pages joined."""
    return {
        s.id: " ".join(page_texts((FIXTURES_DIR / f"{s.id}.pdf").read_bytes())) for s in sources
    }


def _of_type(sources: list[Source], document_type: DocumentType) -> list[Source]:
    # A draft (task 3.3b) prints its type's values, but in the offer's layout.
    found = [s for s in sources if s.type is document_type and not s.draft]
    assert found, document_type
    return found


def _tagged(sources: list[Source], case: HardCase) -> list[Source]:
    tagged = [s for s in sources if case in s.hard_cases]
    assert tagged, case
    return tagged


# --- Payslips --------------------------------------------------------------------------------


def test_payslip_deductions_follow_their_rates(sources: list[Source]) -> None:
    for source in _of_type(sources, DocumentType.PAYSLIP):
        values = PayslipExtraction.model_validate(source.values)
        layout = PayslipLayout.model_validate(source.layout)
        assert values.gross is not None
        for deduction, rate in zip(values.deductions, layout.deduction_rates, strict=True):
            assert deduction.kind is not None and deduction.amount is not None
            if deduction.kind in RATES:
                assert rate == RATES[deduction.kind], (source.id, deduction.kind)
            expected = (Decimal(values.gross.cents) * rate / 100).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
            assert deduction.amount.cents == expected, (source.id, deduction.kind)


def test_payslips_print_the_reference_blocks(sources: list[Source], texts: dict[str, str]) -> None:
    for source in _of_type(sources, DocumentType.PAYSLIP):
        values = PayslipExtraction.model_validate(source.values)
        layout = PayslipLayout.model_validate(source.layout)
        text = _squeeze(texts[source.id])
        for phrase in (
            f"Y-tunnus {layout.business_id}",
            layout.role,
            "Vähennykset yhteensä",
            "Maksetaan tilille (nettopalkka)",
            "Kertymät tältä työnantajalta",
            "Palkkatiedot on ilmoitettu tulorekisteriin.",
        ):
            assert _squeeze(phrase) in text, (source.id, phrase)
        deducted = sum(d.amount.cents for d in values.deductions if d.amount is not None)
        total = format_money(Money.model_validate({"cents": deducted}), "fi")
        assert _squeeze(total) in text, source.id
        for rate in layout.deduction_rates:
            assert _squeeze(f"{rate:.2f} %".replace(".", ",")) in text, (source.id, rate)
        assert values.pay_period is not None and values.pay_period.start is not None
        assert values.pay_period.end is not None
        printed = (
            f"{format_date(values.pay_period.start, 'fi')} - "
            f"{format_date(values.pay_period.end, 'fi')}"
        )
        assert printed in texts[source.id], (source.id, printed)


def test_year_to_date_totals_differ_from_the_month_only_when_tagged(
    sources: list[Source], texts: dict[str, str]
) -> None:
    tagged = {s.id for s in _tagged(sources, HardCase.YTD_TOTALS)}
    for source in _of_type(sources, DocumentType.PAYSLIP):
        values = PayslipExtraction.model_validate(source.values)
        layout = PayslipLayout.model_validate(source.layout)
        assert values.gross is not None
        ytd = layout.year_to_date.gross
        assert ytd.cents >= values.gross.cents, source.id
        assert (ytd.cents != values.gross.cents) == (source.id in tagged), source.id
        assert format_money(ytd, "fi").removesuffix(" €") in texts[source.id], source.id


# --- Kela decisions --------------------------------------------------------------------------


def _one_line_periods(source: Source) -> list[tuple[str, str]]:
    """Both printed forms of every closed period: en dash and spaced hyphen."""
    values = KelaDecisionExtraction.model_validate(source.values)
    found = []
    for row in values.periods:
        if row.period is None or row.period.start is None or row.period.end is None:
            continue
        start = format_date(row.period.start, source.language)
        end = format_date(row.period.end, source.language)
        found.append((f"{start}{EN_DASH}{end}", f"{start} - {end}"))
    return found


def test_kela_periods_print_in_both_formats(sources: list[Source], texts: dict[str, str]) -> None:
    dashed = hyphenated = False
    for source in _of_type(sources, DocumentType.KELA_DECISION):
        for dash_form, hyphen_form in _one_line_periods(source):
            dashed = dashed or dash_form in texts[source.id]
            hyphenated = hyphenated or hyphen_form in texts[source.id]
    assert dashed and hyphenated


def test_a_period_split_over_a_line_break_is_what_it_claims(
    sources: list[Source], texts: dict[str, str]
) -> None:
    for source in _tagged(sources, HardCase.PERIOD_LINE_BREAK):
        assert source.type is DocumentType.KELA_DECISION, source.id
        text = texts[source.id]
        split = [
            forms
            for forms in _one_line_periods(source)
            if not any(form in text for form in forms)
            and any(_squeeze(form) in _squeeze(text) for form in forms)
        ]
        assert split, source.id


_KELA_PHRASES = {
    "fi": {
        "reference": "Päätöksen tunniste",
        "applicant": "Hakija",
        "automated": "Tämä päätös on tehty automaattisesti.",
        "channels.reconsideration": "Voit tehdä oikaisuvaatimuksen OmaKelassa tai kirjallisesti",
        "next_step.reconsideration": "Kela antaa oikaisuvaatimukseen päätöksen.",
        "channels.appeal": "Voit tehdä valituksen OmaKelassa tai kirjallisesti",
        "next_step.appeal": "Jos Kela hyväksyy valituksesi vaatimukset kaikilta osin",
        "post": "olet saanut postitse lähetetyn päätöksen tiedoksi seitsemäntenä päivänä",
        "electronic": "olet saanut sähköisesti lähetetyn päätöksen tiedoksi kolmantena päivänä",
    },
    "sv": {
        "reference": "Beslutets identifierare",
        "applicant": "Sökande",
        "automated": "Detta beslut har fattats automatiskt.",
        "channels.reconsideration": "Du kan begära omprövning i MittFPA eller skriftligen",
        "next_step.reconsideration": "FPA ger ett beslut med anledning av begäran om omprövning.",
        "channels.appeal": "Du kan anföra besvär i MittFPA eller skriftligen",
        "next_step.appeal": "Om FPA godkänner alla yrkanden i dina besvär",
        "post": "ett beslut som skickats per post den sjunde dagen",
        "electronic": "ett elektroniskt skickat beslut den tredje dagen",
    },
}


def test_kela_decisions_print_the_reference_blocks(
    sources: list[Source], texts: dict[str, str]
) -> None:
    automated = 0
    for source in _of_type(sources, DocumentType.KELA_DECISION):
        values = KelaDecisionExtraction.model_validate(source.values)
        layout = KelaDecisionLayout.model_validate(source.layout)
        phrases = _KELA_PHRASES[source.language]
        text = _squeeze(texts[source.id])
        route = values.appeal.type
        assert route is not None, source.id
        for key in ("reference", "applicant", f"channels.{route}", f"next_step.{route}"):
            assert _squeeze(phrases[key]) in text, (source.id, key)
        assert _squeeze(layout.unit) in text, source.id
        assert (_squeeze(phrases["automated"]) in text) == layout.automated, source.id
        # The service rule names the delivery method, so it's printed only when the letter has one.
        for method in ("post", "electronic"):
            printed = _squeeze(phrases[method]) in text
            assert printed == (values.delivery_method == method), (source.id, method)
        automated += layout.automated
        for printed in (values.decision_date, values.sent_date):
            if printed is not None:
                assert _squeeze(format_date(printed, source.language)) in text, source.id
    assert automated


# The appeal route each act gives (task 7.5): a valitus to the board the act names, sent to Kela
# (938/2014 §§ 34-35, 48/2026 §§ 35-36); toimeentulotuki a reconsideration (1412/1997 § 24).
_ROUTES = {
    BenefitCode.HOUSING_ALLOWANCE: AppealType.APPEAL,
    BenefitCode.YLEISTUKI: AppealType.APPEAL,
    BenefitCode.TOIMEENTULOTUKI: AppealType.RECONSIDERATION,
}
_BOARDS = {
    ("fi", BenefitCode.HOUSING_ALLOWANCE): "sosiaaliturvan muutoksenhakulautakunnalta",
    ("fi", BenefitCode.YLEISTUKI): "sosiaaliturva-asioiden muutoksenhakulautakunnalta",
    ("sv", BenefitCode.HOUSING_ALLOWANCE): "besvärsnämnden för social trygghet",
}


def test_kela_decisions_name_the_appeal_route_the_act_gives(
    sources: list[Source], texts: dict[str, str]
) -> None:
    appeals = 0
    for source in _of_type(sources, DocumentType.KELA_DECISION):
        values = KelaDecisionExtraction.model_validate(source.values)
        assert values.benefit is not None, source.id
        assert values.appeal.type is _ROUTES[values.benefit], source.id
        if values.appeal.type is AppealType.APPEAL:
            board = _BOARDS[(source.language, values.benefit)]
            assert _squeeze(board) in _squeeze(texts[source.id]), source.id
            appeals += 1
    assert appeals == 4


# --- Rental agreements -----------------------------------------------------------------------


def test_both_lease_styles_are_in_the_set(sources: list[Source]) -> None:
    styles = {
        RentalAgreementLayout.model_validate(s.layout).style
        for s in _of_type(sources, DocumentType.RENTAL_AGREEMENT)
    }
    assert styles == {"form", "clause"}


def test_a_review_date_is_what_it_claims(sources: list[Source], texts: dict[str, str]) -> None:
    tagged = {s.id for s in _tagged(sources, HardCase.REVIEW_DATE)}
    for source in _of_type(sources, DocumentType.RENTAL_AGREEMENT):
        layout = RentalAgreementLayout.model_validate(source.layout)
        assert (layout.rent_review is not None) == (source.id in tagged), source.id
        if layout.rent_review is None:
            continue
        values = RentalAgreementExtraction.model_validate(source.values)
        assert layout.style == "clause", source.id
        assert values.start_date is not None
        assert layout.rent_review.first > values.start_date, source.id
        assert format_date(layout.rent_review.first, "fi") in texts[source.id], source.id
