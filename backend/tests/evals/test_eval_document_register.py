"""Incomes Register extracts after the official "Raportti tulonsaajalle" template (task 3.3c).

Reference: the co-developer's reports `student-demo/10b` and `student-demo-2/16b` on branch
`demo-docs`. Wages print the template's eight rows per payment and a month total, without an
earning period; benefits print their earning period in the row. The section for other income
is assumed (the template shows none; owner, 2026-10-14).

Every register source also renders in a second design after the co-developer's reports (task
3.3d), so the eval can tell whether extraction survives a redesign; the text-layer tests run on
both designs.
"""

import copy
import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest

from raindeer.domain.extraction.incomes_register_extract import (
    IncomesRegisterExtraction,
    IncomeType,
)
from raindeer.domain.extraction.payslip import DeductionKind, PayslipExtraction
from raindeer.domain.kinds import DocumentType
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import EN_DASH, format_amount, format_date
from raindeer.evals.documents.generate import MANIFEST_NAME
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.layout import FOOTER, build_pdf
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, SOURCES_DIR
from raindeer.evals.documents.renderers import render
from raindeer.evals.documents.renderers.incomes_register_extract import IncomesRegisterLayout
from raindeer.evals.documents.renderers.payslip import PayslipLayout
from raindeer.evals.documents.sources import (
    HardCase,
    PiiCategory,
    Source,
    SourceError,
    load_sources,
)
from raindeer.evals.documents.text import page_texts
from raindeer.intake.catalog import load_document_specs
from raindeer.intake.validation import validate_extraction

# Employee rates as on the payslips (test_eval_document_layouts.py) and in reference 16b.
PENSION_RATE = Decimal("7.30")
UNEMPLOYMENT_RATE = Decimal("0.89")


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _share(gross: Money, rate: Decimal) -> Money:
    cents = (Decimal(gross.cents) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Money(cents=int(cents))


@pytest.fixture(scope="module")
def sources() -> list[Source]:
    return load_sources(SOURCES_DIR)


@pytest.fixture(scope="module")
def registers(sources: list[Source]) -> list[Source]:
    found = [s for s in sources if s.type is DocumentType.INCOMES_REGISTER_EXTRACT]
    assert len(found) == 4
    return found


@pytest.fixture(scope="module")
def golden() -> dict[str, GoldenDocument]:
    return load_golden(GOLDEN_DIR)


@pytest.fixture(scope="module", params=["plain", "restyled"])
def design(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def _pdf_name(document: GoldenDocument, design: str) -> str:
    if design == "plain":
        return document.renderings.pdf
    assert document.renderings.restyled is not None, document.id
    return document.renderings.restyled


@pytest.fixture(scope="module")
def pages(
    registers: list[Source], golden: dict[str, GoldenDocument], design: str
) -> dict[str, list[str]]:
    """The text layer per page of each register extract, in the design under test."""
    return {
        s.id: page_texts((FIXTURES_DIR / _pdf_name(golden[s.id], design)).read_bytes())
        for s in registers
    }


def _extract(source: Source) -> IncomesRegisterExtraction:
    return IncomesRegisterExtraction.model_validate(source.values)


# --- Cover and running head ------------------------------------------------------------------


def test_the_cover_names_the_recipient_and_the_period(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        period = _extract(source).reporting_period
        assert period is not None and period.start is not None and period.end is not None
        person = source.party("person")
        cover = _squeeze(pages[source.id][0])
        for phrase in (
            "Raportti tulonsaajalle",
            "TULOREKISTERIOTE",
            f"Tulonsaaja: {person.name}",
            f"Tunniste {person.hetu}",
            "Tunnisteen tyyppi: Henkilötunnus (suomalainen)",
            f"Aikaväli: {format_date(period.start, 'fi')}{EN_DASH}{format_date(period.end, 'fi')}",
        ):
            assert _squeeze(phrase) in cover, (source.id, phrase)
        # The cover holds no payments.
        assert "Maksaja" not in cover, source.id


def test_every_page_after_the_cover_carries_the_running_head(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        period = _extract(source).reporting_period
        assert period is not None and period.start is not None and period.end is not None
        head = _squeeze(
            f"Tulorekisteriote Aikaväli: {format_date(period.start, 'fi')}-"
            f"{format_date(period.end, 'fi')}"
        )
        later = pages[source.id][1:]
        assert later, source.id
        assert all(head in _squeeze(page) for page in later), source.id
        assert head not in _squeeze(pages[source.id][0]), source.id


# --- Entries ---------------------------------------------------------------------------------


def test_wage_entries_have_no_earning_period(registers: list[Source]) -> None:
    # The template prints wages by payment date only (finding 1, owner 2026-10-14).
    for source in registers:
        for entry in _extract(source).entries:
            if entry.income_type is IncomeType.WAGES:
                assert entry.earning_period is None, (source.id, entry.payment_date)


def test_benefit_rows_print_their_earning_period(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    checked = 0
    for source in registers:
        layout = IncomesRegisterLayout.model_validate(source.layout)
        text = _squeeze(" ".join(pages[source.id]))
        for entry, row in zip(_extract(source).entries, layout.entries, strict=True):
            if entry.income_type is IncomeType.WAGES or entry.earning_period is None:
                continue
            period = entry.earning_period
            assert period.start is not None and period.end is not None
            assert entry.gross is not None
            printed = (
                f"{row.label}, ajalle {format_date(period.start, 'fi')}{EN_DASH}"
                f"{format_date(period.end, 'fi')} {format_amount(entry.gross)}"
            )
            assert _squeeze(printed) in text, (source.id, printed)
            checked += 1
    assert checked >= 10


def test_payers_print_with_their_business_id(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        layout = IncomesRegisterLayout.model_validate(source.layout)
        text = _squeeze(" ".join(pages[source.id]))
        for entry in _extract(source).entries:
            assert entry.payer is not None
            payer = layout.payers[entry.payer]
            heading = f"Maksaja: {entry.payer}"
            if payer.business_id is not None:
                heading += f", {payer.business_id}"
            assert _squeeze(heading) in text, (source.id, heading)


def test_entries_follow_the_printed_order(registers: list[Source]) -> None:
    """Wages, benefits, other income; by payer in order of appearance, then by payment date.
    The spec lists entries in the order printed."""
    sections = [IncomeType.WAGES, IncomeType.BENEFIT, IncomeType.OTHER]
    for source in registers:
        entries = _extract(source).entries
        payers = list(dict.fromkeys(e.payer for e in entries))
        keys = []
        for entry in entries:
            assert entry.income_type is not None and entry.payment_date is not None
            keys.append(
                (
                    sections.index(entry.income_type),
                    payers.index(entry.payer),
                    entry.payment_date,
                )
            )
        assert keys == sorted(keys), source.id


# --- Wage rows and month totals --------------------------------------------------------------


def test_wage_payments_print_the_template_rows(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        layout = IncomesRegisterLayout.model_validate(source.layout)
        text = _squeeze(" ".join(pages[source.id]))
        for entry in _extract(source).entries:
            if entry.income_type is not IncomeType.WAGES:
                continue
            assert entry.payer is not None and entry.gross is not None
            assert entry.payment_date is not None
            rate = layout.payers[entry.payer].withholding_rate
            assert rate is not None, (source.id, entry.payer)
            amount = format_amount(entry.gross)
            block = (
                f"{format_date(entry.payment_date, 'fi')} Suoritukset yhteensä {amount}"
                f" Työeläkevakuutusmaksun perusteena olevat tulot {amount}"
            )
            assert _squeeze(block) in text, (source.id, block)
            for label, share in (
                ("Työntekijän työeläkevakuutusmaksut", _share(entry.gross, PENSION_RATE)),
                ("Työntekijän työttömyysvakuutusmaksut", _share(entry.gross, UNEMPLOYMENT_RATE)),
                ("Ennakonpidätykset", _share(entry.gross, rate)),
            ):
                assert _squeeze(f"{label} {format_amount(share)}") in text, (source.id, label)


def test_register_wages_agree_with_the_payslips(
    sources: list[Source], registers: list[Source], pages: dict[str, list[str]]
) -> None:
    """A payslip paid within its persona's extract is a wage entry there, with the payslip's
    gross, its rates and the tax it withheld printed."""
    by_persona = {s.persona: s for s in registers}
    checked = 0
    for source in sources:
        if source.type is not DocumentType.PAYSLIP or source.draft:
            continue
        payslip = PayslipExtraction.model_validate(source.values)
        assert payslip.employer is not None and payslip.gross is not None
        register = by_persona[source.persona]
        period = _extract(register).reporting_period
        assert period is not None and period.start is not None and period.end is not None
        assert payslip.payment_date is not None
        if not period.start <= payslip.payment_date <= period.end:
            continue
        (entry,) = (
            e
            for e in _extract(register).entries
            if e.payer == payslip.employer and e.payment_date == payslip.payment_date
        )
        assert entry.income_type is IncomeType.WAGES and entry.gross == payslip.gross
        payer = IncomesRegisterLayout.model_validate(register.layout).payers[payslip.employer]
        rates = PayslipLayout.model_validate(source.layout).deduction_rates
        expected = {
            DeductionKind.WITHHOLDING_TAX: payer.withholding_rate,
            DeductionKind.PENSION: PENSION_RATE,
            DeductionKind.UNEMPLOYMENT_INSURANCE: UNEMPLOYMENT_RATE,
        }
        text = _squeeze(" ".join(pages[register.id]))
        for deduction, rate in zip(payslip.deductions, rates, strict=True):
            if deduction.kind not in expected:
                continue
            assert rate == expected[deduction.kind], (source.id, deduction.kind)
            assert deduction.amount is not None
            assert _squeeze(format_amount(deduction.amount)) in text, (source.id, deduction.kind)
        withheld = next(
            d.amount for d in payslip.deductions if d.kind is DeductionKind.WITHHOLDING_TAX
        )
        assert withheld is not None
        assert _squeeze(f"Ennakonpidätykset {format_amount(withheld)}") in text, source.id
        checked += 1
    # aleksi-payslip-2026-08 is paid before his extract's period.
    assert checked == 4


def test_a_month_total_differs_from_its_payments(
    sources: list[Source], pages: dict[str, list[str]]
) -> None:
    """Hard case `register_month_total`: two wage payments from one payer in one month, so the
    extractor can't take the month total for a payment."""
    tagged = [s for s in sources if HardCase.REGISTER_MONTH_TOTAL in s.hard_cases]
    assert tagged
    for source in tagged:
        assert source.type is DocumentType.INCOMES_REGISTER_EXTRACT, source.id
        wages = [e for e in _extract(source).entries if e.income_type is IncomeType.WAGES]
        months = Counter(
            (e.payer, e.payment_date.year, e.payment_date.month)
            for e in wages
            if e.payment_date is not None
        )
        (payer, year, month), count = months.most_common(1)[0]
        assert count >= 2, source.id
        payments = [
            e.gross.cents
            for e in wages
            if e.payer == payer
            and e.payment_date is not None
            and (e.payment_date.year, e.payment_date.month) == (year, month)
            and e.gross is not None
        ]
        total = Money(cents=sum(payments))
        assert total.cents not in payments, source.id
        printed = f"Kuukausi yhteensä Suoritukset yhteensä {format_amount(total)}"
        assert _squeeze(printed) in _squeeze(" ".join(pages[source.id])), source.id


# --- Source checks ---------------------------------------------------------------------------


def _jari(sources: list[Source]) -> Source:
    # Wages, benefits and other income: every guard has something to break.
    (source,) = (s for s in sources if s.id == "jari-incomes-register")
    return source


def _wage_period(values: dict[str, Any], layout: dict[str, Any]) -> None:
    values["entries"][0]["earning_period"] = {"start": "2026-08-01", "end": "2026-08-15"}


def _wage_label(values: dict[str, Any], layout: dict[str, Any]) -> None:
    layout["entries"][0] = {"label": "Tuntipalkka"}


def _benefit_without_tax(values: dict[str, Any], layout: dict[str, Any]) -> None:
    del layout["entries"][2]["withholding"]


def _one_layout_entry_short(values: dict[str, Any], layout: dict[str, Any]) -> None:
    layout["entries"].pop()


def _payer_without_layout(values: dict[str, Any], layout: dict[str, Any]) -> None:
    del layout["payers"]["Vakuutusosakeyhtiö Esimerkki"]


def _unused_payer_layout(values: dict[str, Any], layout: dict[str, Any]) -> None:
    layout["payers"]["Kirjapaino Aaltonen Oy"] = {"withholding_rate": "20.00"}


def _out_of_order(values: dict[str, Any], layout: dict[str, Any]) -> None:
    entries = values["entries"]
    entries[0], entries[2] = entries[2], entries[0]
    layout["entries"][0], layout["entries"][2] = layout["entries"][2], layout["entries"][0]


def _two_wages_one_day(values: dict[str, Any], layout: dict[str, Any]) -> None:
    values["entries"][1]["payment_date"] = values["entries"][0]["payment_date"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_wage_period, "wages print no earning period"),
        (_wage_label, "wages print no earning period"),
        (_benefit_without_tax, "needs label and tax"),
        (_one_layout_entry_short, "one layout entry per entry"),
        (_payer_without_layout, "no layout for payer"),
        (_unused_payer_layout, "a payer layout for each payer"),
        (_out_of_order, "printed order"),
        (_two_wages_one_day, "one wage entry per payer and payment date"),
    ],
)
def test_the_renderer_refuses_a_source_that_breaks_the_layout(
    sources: list[Source],
    change: Callable[[dict[str, Any], dict[str, Any]], None],
    message: str,
) -> None:
    source = _jari(sources)
    values, layout = copy.deepcopy(source.values), copy.deepcopy(source.layout)
    assert values is not None
    change(values, layout)
    broken = source.model_copy(update={"values": values, "layout": layout})
    with pytest.raises(SourceError, match=message):
        render(broken)


# --- Grounding -------------------------------------------------------------------------------


def test_the_grounding_check_finds_every_golden_value(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    """The golden extraction passes task 3.6's validation on the rendering's text layer: every
    critical value, the income types included ("palkat", "etuudet"), is grounded."""
    spec = load_document_specs()[DocumentType.INCOMES_REGISTER_EXTRACT]
    for source in registers:
        result = validate_extraction(
            spec, _extract(source), "\n".join(pages[source.id]), source.received
        )
        assert result.needs_review() == {}, source.id


# --- Second design (task 3.3d) ---------------------------------------------------------------


def test_every_register_extract_has_a_second_design(
    sources: list[Source], golden: dict[str, GoldenDocument]
) -> None:
    for source in sources:
        renderings = golden[source.id].renderings
        if source.type is DocumentType.INCOMES_REGISTER_EXTRACT:
            assert source.restyled, source.id
            assert renderings.restyled == f"{source.id}.restyled.pdf"
            assert renderings.restyled_scan == f"{source.id}.restyled.scan.pdf"
        else:
            assert not source.restyled, source.id
            assert renderings.restyled is None and renderings.restyled_scan is None, source.id


def test_only_a_register_source_can_be_restyled(sources: list[Source]) -> None:
    (payslip,) = (s for s in sources if s.id == "aleksi-payslip-2026-09")
    raw = payslip.model_dump(mode="json", exclude={"sha256"}) | {"restyled": True}
    with pytest.raises(ValueError, match="only an Incomes Register extract has a second design"):
        Source.model_validate(raw | {"sha256": payslip.sha256})


def test_a_second_design_needs_the_type_and_the_flag(registers: list[Source]) -> None:
    (source,) = (s for s in registers if s.id == "jari-incomes-register")
    with pytest.raises(SourceError, match="not marked restyled"):
        render(source.model_copy(update={"restyled": False}), restyled=True)
    payslip = source.model_copy(update={"type": DocumentType.PAYSLIP})
    with pytest.raises(SourceError, match="no second design for payslip"):
        render(payslip, restyled=True)


def test_the_committed_second_design_matches_its_source(
    registers: list[Source], golden: dict[str, GoldenDocument]
) -> None:
    manifest = json.loads((FIXTURES_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    for source in registers:
        renderings = golden[source.id].renderings
        entry = manifest["documents"][source.id]
        for key, name in (
            ("restyled", renderings.restyled),
            ("restyled_scan", renderings.restyled_scan),
        ):
            assert name is not None and entry[key]["file"] == name, source.id
            committed = hashlib.sha256((FIXTURES_DIR / name).read_bytes()).hexdigest()
            assert committed == entry[key]["sha256"], name
        fresh = build_pdf(render(source, restyled=True))
        assert hashlib.sha256(fresh).hexdigest() == entry["restyled"]["sha256"], (
            f"{source.id}: run `just documents`"
        )


_DECORATION = {"TEST", "Maksupäivä", "Tulon", "tai", "maksun", "tyyppi", "Summa"}


def test_the_second_design_looks_different_and_says_the_same(
    registers: list[Source], golden: dict[str, GoldenDocument]
) -> None:
    """Different bytes, the same words: every word of the plain text layer, as often as it
    occurs, is in the restyled one. The restyled one adds only page numbers, the watermark and,
    where a table breaks across pages at another row, its repeated head."""
    for source in registers:
        renderings = golden[source.id].renderings
        assert renderings.restyled is not None
        plain = page_texts((FIXTURES_DIR / renderings.pdf).read_bytes())
        restyled = page_texts((FIXTURES_DIR / renderings.restyled).read_bytes())
        assert plain != restyled, source.id
        plain_words = Counter(" ".join(plain).split())
        restyled_words = Counter(" ".join(restyled).split())
        missing = plain_words - restyled_words
        assert not missing, (source.id, missing)
        added = restyled_words - plain_words
        extra = [w for w in added if w not in _DECORATION and not re.fullmatch(r"\d+\(\d+\)", w)]
        assert not extra, (source.id, extra)


def test_the_second_design_numbers_its_pages_after_the_cover(
    registers: list[Source], golden: dict[str, GoldenDocument]
) -> None:
    for source in registers:
        restyled = golden[source.id].renderings.restyled
        assert restyled is not None
        pages = page_texts((FIXTURES_DIR / restyled).read_bytes())
        count = len(pages) - 1
        for number, text in enumerate(pages[1:], start=1):
            assert f"{number}({count})" in text, (source.id, number)


def test_every_restyled_scan_is_an_image_of_each_page(
    registers: list[Source], golden: dict[str, GoldenDocument]
) -> None:
    for source in registers:
        renderings = golden[source.id].renderings
        assert renderings.restyled is not None and renderings.restyled_scan is not None
        pdf = page_texts((FIXTURES_DIR / renderings.restyled).read_bytes())
        scan = page_texts((FIXTURES_DIR / renderings.restyled_scan).read_bytes())
        assert len(scan) == len(pdf), source.id
        assert all(not text.strip() for text in scan), source.id


# The 3.3 text-layer checks (test_eval_documents.py), for both designs.

_PII_PATTERNS = {
    PiiCategory.HETU: re.compile(r"\b\d{6}[-+A-FU-Y]\d{3}[0-9A-Y]\b"),
    PiiCategory.IBAN: re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b"),
    PiiCategory.EMAIL: re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    PiiCategory.PHONE: re.compile(r"\b0\d{1,2} \d{3} \d{4}\b"),
}


def test_every_page_carries_the_test_footer(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        for number, text in enumerate(pages[source.id], start=1):
            assert FOOTER["fi"].format(page=number) in text, (source.id, number)


def test_pii_is_printed_and_listed(registers: list[Source], pages: dict[str, list[str]]) -> None:
    for source in registers:
        text = " ".join(pages[source.id])
        pii = source.pii()
        for category, values in pii.items():
            for value in values:
                assert value in text, (source.id, category, value)
        for category, pattern in _PII_PATTERNS.items():
            for found in pattern.findall(text):
                assert found in pii[category], (source.id, category, found)


def test_every_golden_value_is_printed(
    registers: list[Source], pages: dict[str, list[str]]
) -> None:
    for source in registers:
        extraction = _extract(source)
        text = _squeeze(" ".join(pages[source.id]))
        period = extraction.reporting_period
        assert period is not None and period.start is not None and period.end is not None
        printed = [format_date(period.start, "fi"), format_date(period.end, "fi")]
        for entry in extraction.entries:
            assert entry.payer is not None and entry.gross is not None
            assert entry.payment_date is not None
            printed += [entry.payer, format_date(entry.payment_date, "fi")]
            printed.append(format_amount(entry.gross))
            if entry.earning_period is not None:
                assert entry.earning_period.start is not None
                assert entry.earning_period.end is not None
                printed.append(format_date(entry.earning_period.start, "fi"))
                printed.append(format_date(entry.earning_period.end, "fi"))
        for form in printed:
            assert _squeeze(form) in text, (source.id, form)
