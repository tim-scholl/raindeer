"""intake/validation: the spec's plausibility rules and the grounding check (ADR-0016).

Payloads are the hand-written TEST samples in `samples/`; each type has a TEST text that grounds
every critical value of its sample. A case changes the payload and/or the text and lists every
field it expects `needs_review`, with its reason codes.
"""

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.payslip import PayslipExtraction
from raindeer.domain.kinds import DocumentType
from raindeer.intake.catalog import DocumentSpec, load_document_specs
from raindeer.intake.validation import (
    FieldStatus,
    ReasonCode,
    amounts_in,
    dates_in,
    validate_extraction,
)

SAMPLES = Path(__file__).parent / "samples"
SPECS = load_document_specs()
RECEIVED = date(2026, 9, 17)

M = ReasonCode.MISSING
N = ReasonCode.NOT_IN_TEXT
R = ReasonCode.OUT_OF_RANGE
O = ReasonCode.DATE_ORDER  # noqa: E741
W = ReasonCode.OUTSIDE_PERIOD
P = ReasonCode.PERIOD_ORDER
S = ReasonCode.SUM_MISMATCH

KELA = DocumentType.KELA_DECISION
REGISTER = DocumentType.INCOMES_REGISTER_EXTRACT
PAYSLIP = DocumentType.PAYSLIP
RENTAL = DocumentType.RENTAL_AGREEMENT
INVOICE = DocumentType.INVOICE

TEXTS = {
    KELA: (
        "TEST Kela - Päätös yleisestä asumistuesta\n"
        "Päätöspäivä 14.9.2026   Päätös lähetetty postitse 15.9.2026\n"
        "Asumistuki 1.8.2026\u201330.9.2026   412,30 € kuukaudessa, tulot 0,00 €\n"
        "1.10.2026 alkaen   288,15 € kuukaudessa, tulot 1 200,00 €\n"
        "Muutoksenhakuohje: Voit hakea muutosta tekemällä oikaisuvaatimuksen 30 päivän\n"
        "kuluessa. Lähetä se osoitteeseen Kela.\n"
    ),
    REGISTER: (
        "TEST Tulorekisteri - Tulotiedot ajalta 1.6.2026\u201331.8.2026\n"
        "Maksaja TEST Oy   Palkka   Maksupäivä 15.7.2026   Ansaintajakso 1.6.2026\u201330.6.2026\n"
        "   1 200,00\n"
        "Maksaja Kela   Etuus   Maksupäivä 4.8.2026   350,00\n"
    ),
    PAYSLIP: (
        "TEST Oy   Palkkalaskelma\n"
        "Palkkakausi 01.08.2026 - 31.08.2026   Maksupäivä 15.09.2026\n"
        "Bruttopalkka 1 200,00\n"
        "Ennakonpidätys 120,00\nTyöeläkemaksu 87,00\nTyöttömyysvakuutusmaksu 7,08\n"
        "Nettopalkka 985,92 €\n"
    ),
    RENTAL: (
        "TEST Huoneenvuokrasopimus, allekirjoitettu Tampereella 10.12.2025\n"
        "Vuokrasuhde alkaa 1.1.2026 ja on voimassa toistaiseksi.\n"
        "Vuokra 650,00 € kuukaudessa. Vesimaksu 25,00 € kuukaudessa.\n"
        "Vuokravakuus 1 300,00 €.\n"
    ),
    INVOICE: (
        "TEST Hammasklinikka Oy   Lasku\n"
        "Laskun päivä 2.9.2026   Eräpäivä 30.9.2026\n"
        "Hammashoito, tarkastus   Yhteensä 345,00 €\n"
    ),
}


def sample(document_type: DocumentType) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((SAMPLES / f"{document_type}.json").read_text())
    return payload


def set_path(payload: dict[str, Any], path: str, value: object) -> None:
    """`periods[1].amount` style paths into a JSON payload."""
    *parents, last = path.split(".")
    node: Any = payload
    for part in parents:
        name, _, index = part.partition("[")
        node = node[name]
        if index:
            node = node[int(index.rstrip("]"))]
    node[last] = value


def run(
    document_type: DocumentType,
    changes: dict[str, object] | None = None,
    replace: tuple[tuple[str, str], ...] = (),
    received_on: date = RECEIVED,
) -> Any:
    payload = sample(document_type)
    for path, value in (changes or {}).items():
        set_path(payload, path, value)
    text = TEXTS[document_type]
    for old, new in replace:
        assert old in text, old
        text = text.replace(old, new)
    extraction = EXTRACTION_MODELS[document_type].model_validate(payload)
    return validate_extraction(SPECS[document_type], extraction, text, received_on)


def needs_review(result: Any) -> dict[str, set[ReasonCode]]:
    return {
        path: set(check.reasons)
        for path, check in result.fields.items()
        if check.status is FieldStatus.NEEDS_REVIEW
    }


def money(cents: int) -> dict[str, int]:
    return {"cents": cents}


def period(start: str | None, end: str | None) -> dict[str, str | None]:
    return {"start": start, "end": end}


# (id, type, payload changes, text replacements, expected needs_review)
CASES: list[tuple[str, DocumentType, dict[str, object], tuple[tuple[str, str], ...], dict]] = [
    # --- Kela decision ------------------------------------------------------------------------
    ("kela-all-grounded", KELA, {}, (), {}),
    (
        "kela-invented-amount",
        KELA,
        {"periods[0].amount": money(41231)},
        (),
        {"periods[0].amount": {N}},
    ),
    ("kela-invented-date", KELA, {"decision_date": "2026-09-13"}, (), {"decision_date": {N}}),
    (
        "kela-sent-before-decision",
        KELA,
        {"decision_date": "2026-09-15", "sent_date": "2026-09-14"},
        (("Päätöspäivä 14.9.2026", "Päätöspäivä 15.9.2026 (lähetys 14.9.2026)"),),
        {"decision_date": {O}, "sent_date": {O}},
    ),
    (
        "kela-decision-after-received",
        KELA,
        {"decision_date": "2026-09-18"},
        (("14.9.2026", "18.9.2026"),),
        {"decision_date": {R, O}, "sent_date": {O}},
    ),
    (
        "kela-decision-too-old",
        KELA,
        {"decision_date": "2023-09-16"},
        (("14.9.2026", "16.9.2023"),),
        {"decision_date": {R}},
    ),
    (
        "kela-decision-three-years-back",
        KELA,
        {"decision_date": "2023-09-17"},
        (("14.9.2026", "17.9.2023"),),
        {},
    ),
    (
        "kela-period-reversed",
        KELA,
        {"periods[0].period": period("2026-08-01", "2026-07-31")},
        (("1.8.2026\u201330.9.2026", "1.8.2026\u201331.7.2026"),),
        {"periods[0].period": {P}},
    ),
    (
        "kela-period-end-invented",
        KELA,
        {"periods[0].period": period("2026-08-01", "2026-10-31")},
        (),
        {"periods[0].period": {N}},
    ),
    (
        "kela-amount-above-bound",
        KELA,
        {"periods[1].amount": money(500001)},
        (("288,15", "5 000,01"),),
        {"periods[1].amount": {R}},
    ),
    (
        "kela-appeal-days-out-of-range",
        KELA,
        {"appeal.period_days": 7},
        (("30 päivän", "7 päivän"),),
        {"appeal.period_days": {R}},
    ),
    (
        "kela-appeal-days-invented",
        KELA,
        {"appeal.period_days": 14},
        (),
        {"appeal.period_days": {N}},
    ),
    ("kela-benefit-not-in-text", KELA, {"benefit": "yleistuki"}, (), {"benefit": {N}}),
    (
        "kela-delivery-not-in-text",
        KELA,
        {"delivery_method": "electronic"},
        (),
        {"delivery_method": {N}},
    ),
    # `posti` was dropped from the post terms: a postal address doesn't ground the delivery method.
    (
        "kela-postal-address-not-delivery",
        KELA,
        {},
        (("lähetetty postitse", "Postiosoite PL 10, lähetetty"),),
        {"delivery_method": {N}},
    ),
    ("kela-appeal-type-not-in-text", KELA, {"appeal.type": "appeal"}, (), {"appeal.type": {N}}),
    (
        "kela-recipient-over-line-break",
        KELA,
        {"appeal.recipient": "Kela, PL 10, 00056 KELA"},
        (("osoitteeseen Kela.", "osoitteeseen Kela, PL 10,\n00056 KELA."),),
        {},
    ),
    (
        "kela-recipient-invented",
        KELA,
        {"appeal.recipient": "Kela, PL 50, 00601 Helsinki"},
        (),
        {"appeal.recipient": {N}},
    ),
    ("kela-sent-date-missing", KELA, {"sent_date": None}, (), {"sent_date": {M}}),
    # An empty answer would be a substring of any text.
    ("kela-recipient-empty", KELA, {"appeal.recipient": ""}, (), {"appeal.recipient": {M}}),
    ("kela-recipient-blank", KELA, {"appeal.recipient": " \n"}, (), {"appeal.recipient": {M}}),
    # The day of a date is no number of days.
    (
        "kela-appeal-days-from-date",
        KELA,
        {"appeal.period_days": 14},
        (("Päätöspäivä 14.9.2026", "Päätöspäivä 14. syyskuuta 2026 (2026-09-14)"),),
        {"appeal.period_days": {N}},
    ),
    (
        "kela-yearless-period-start",
        KELA,
        {},
        (("1.8.2026\u201330.9.2026", "1.8.\u201330.9.2026"),),
        {},
    ),
    (
        "kela-yearless-start-day-only",
        KELA,
        {"periods[0].period": period("2026-08-01", "2026-08-31")},
        (("1.8.2026\u201330.9.2026", "1.\u201331.8.2026"),),
        {},
    ),
    (
        "kela-date-with-month-name",
        KELA,
        {},
        (("Päätöspäivä 14.9.2026", "Päätöspäivä 14. syyskuuta 2026"),),
        {},
    ),
    (
        "kela-swedish",
        KELA,
        {},
        (
            ("asumistuesta", "bostadsbidrag"),
            ("Asumistuki", "Period"),
            ("postitse", "per post"),
            ("14.9.2026", "14 september 2026"),
            ("oikaisuvaatimuksen", "omprövning"),
        ),
        {},
    ),
    # --- Incomes Register extract -------------------------------------------------------------
    ("register-all-grounded", REGISTER, {}, (), {}),
    (
        "register-payment-outside-period",
        REGISTER,
        {"entries[1].payment_date": "2026-09-04"},
        (("4.8.2026", "4.9.2026"),),
        {"entries[1].payment_date": {W}, "reporting_period": {W}},
    ),
    (
        "register-earning-period-reversed",
        REGISTER,
        {"entries[0].earning_period": period("2026-06-30", "2026-06-01")},
        (("1.6.2026\u201330.6.2026", "30.6.2026\u20131.6.2026"),),
        {"entries[0].earning_period": {P}},
    ),
    (
        "register-invented-gross",
        REGISTER,
        {"entries[1].gross": money(53000)},
        (),
        {"entries[1].gross": {N}},
    ),
    (
        "register-income-type-not-in-text",
        REGISTER,
        {"entries[1].income_type": "wages"},
        (("Palkka", "Ansio"),),
        {"entries[0].income_type": {N}, "entries[1].income_type": {N}},
    ),
    ("register-income-type-other", REGISTER, {"entries[1].income_type": "other"}, (), {}),
    (
        "register-iso-dates",
        REGISTER,
        {},
        (("15.7.2026", "2026-07-15"), ("4.8.2026", "2026-08-04")),
        {},
    ),
    (
        "register-two-digit-years",
        REGISTER,
        {},
        (("15.7.2026", "15.7.26"), ("4.8.2026", "04.08.26")),
        {},
    ),
    (
        "register-entry-gross-missing",
        REGISTER,
        {"entries[0].gross": None},
        (),
        {"entries[0].gross": {M}},
    ),
    # --- Payslip ------------------------------------------------------------------------------
    ("payslip-all-grounded", PAYSLIP, {}, (), {}),
    (
        "payslip-sum-mismatch",
        PAYSLIP,
        {"net": money(98593)},
        (("985,92", "985,93"),),
        {
            "gross": {S},
            "net": {S},
            "deductions[0].amount": {S},
            "deductions[1].amount": {S},
            "deductions[2].amount": {S},
        },
    ),
    ("payslip-amount-split-in-thousands", PAYSLIP, {}, (("1 200,00", "1\n200,00"),), {}),
    ("payslip-amount-split-after-comma", PAYSLIP, {}, (("1 200,00", "1 200,\n00"),), {}),
    ("payslip-amount-no-break-space", PAYSLIP, {}, (("1 200,00", "1\u00a0200,00"),), {}),
    ("payslip-amount-dot-thousands", PAYSLIP, {}, (("1 200,00", "1.200,00"),), {}),
    ("payslip-payment-date-short-year", PAYSLIP, {}, (("15.09.2026", "15.9.26"),), {}),
    (
        "payslip-payment-14-days-ahead",
        PAYSLIP,
        {"payment_date": "2026-10-01"},
        (("15.09.2026", "1.10.2026"),),
        {},
    ),
    (
        "payslip-payment-15-days-ahead",
        PAYSLIP,
        {"payment_date": "2026-10-02"},
        (("15.09.2026", "2.10.2026"),),
        {"payment_date": {R}},
    ),
    (
        "payslip-deduction-missing",
        PAYSLIP,
        {"deductions[1].amount": None},
        (),
        {"deductions[1].amount": {M}},
    ),
    # --- Rental agreement ---------------------------------------------------------------------
    ("rental-until-further-notice", RENTAL, {}, (), {"end_date": {M}}),
    (
        "rental-fixed-term",
        RENTAL,
        {"end_date": "2026-12-31"},
        (("on voimassa toistaiseksi", "päättyy 31.12.2026"),),
        {},
    ),
    (
        "rental-end-before-start",
        RENTAL,
        {"end_date": "2025-12-31"},
        (("on voimassa toistaiseksi", "päättyy 31.12.2025"),),
        {"start_date": {O}, "end_date": {O}},
    ),
    ("rental-whole-euros-sign", RENTAL, {}, (("650,00 €", "650 €"),), {"end_date": {M}}),
    ("rental-whole-euros-e", RENTAL, {}, (("650,00 €", "650 e"),), {"end_date": {M}}),
    ("rental-whole-euros-dash", RENTAL, {}, (("650,00 €", "650,-"),), {"end_date": {M}}),
    ("rental-whole-euros-euroa", RENTAL, {}, (("650,00 €", "650 euroa"),), {"end_date": {M}}),
    (
        "rental-invented-deposit",
        RENTAL,
        {"deposit": money(195000)},
        (),
        {"deposit": {N}, "end_date": {M}},
    ),
    (
        "rental-utilities-above-bound",
        RENTAL,
        {"utilities_monthly": money(60000)},
        (("25,00", "600,00"),),
        {"utilities_monthly": {R}, "end_date": {M}},
    ),
    # A year in the text is no amount: whole euros need a currency marker.
    (
        "rental-year-is-no-amount",
        RENTAL,
        {"rent_monthly": money(202600)},
        (("Vuokrasuhde alkaa", "Vuonna 2026 vuokrasuhde alkaa"),),
        {"rent_monthly": {N}, "end_date": {M}},
    ),
    # signed_date isn't critical: no grounding, but its rule still applies.
    (
        "rental-signed-in-future",
        RENTAL,
        {"signed_date": "2026-10-01"},
        (),
        {"signed_date": {R}, "end_date": {M}},
    ),
    # --- Invoice ------------------------------------------------------------------------------
    ("invoice-all-grounded", INVOICE, {}, (), {}),
    (
        "invoice-due-before-invoice-date",
        INVOICE,
        {"due_date": "2026-09-01"},
        (("30.9.2026", "1.9.2026"),),
        {"invoice_date": {O}, "due_date": {O}},
    ),
    ("invoice-category-not-in-text", INVOICE, {"category": "health_care"}, (), {"category": {N}}),
    ("invoice-category-other", INVOICE, {"category": "other"}, (), {}),
    ("invoice-amount-eur", INVOICE, {}, (("345,00 €", "345,00 EUR"),), {}),
    ("invoice-whole-euros-eur", INVOICE, {}, (("345,00 €", "345 EUR"),), {}),
    ("invoice-invented-due-date", INVOICE, {"due_date": "2026-10-30"}, (), {"due_date": {N}}),
    (
        "invoice-zero-padded-dates",
        INVOICE,
        {},
        (("2.9.2026", "02.09.2026"), ("30.9.2026", "30. 9. 2026")),
        {},
    ),
    ("invoice-swedish-month", INVOICE, {}, (("2.9.2026", "2 september 2026"),), {}),
    (
        "invoice-category-inflected",
        INVOICE,
        {},
        (("Hammashoito", "Hammashoidon (hammaslääkärin)"),),
        {},
    ),
    (
        "invoice-part-of-larger-number",
        INVOICE,
        {"amount_due": money(4500)},
        (),
        {"amount_due": {N}},
    ),
]


@pytest.mark.parametrize(
    ("document_type", "changes", "replace", "expected"),
    [pytest.param(*case[1:], id=case[0]) for case in CASES],
)
def test_validation_table(
    document_type: DocumentType,
    changes: dict[str, object],
    replace: tuple[tuple[str, str], ...],
    expected: dict[str, set[ReasonCode]],
) -> None:
    result = run(document_type, changes, replace)
    assert needs_review(result) == expected


def test_table_covers_every_type_with_forty_cases() -> None:
    assert len(CASES) >= 40
    assert {case[1] for case in CASES} == set(EXTRACTION_MODELS)


def test_every_leaf_gets_a_status() -> None:
    result = run(KELA)
    assert set(result.fields) == {
        "authority",
        "benefit",
        "decision_date",
        "sent_date",
        "delivery_method",
        "legal_basis",
        "appeal.type",
        "appeal.recipient",
        "appeal.period_days",
        "periods[0].period",
        "periods[0].amount",
        "periods[0].income_basis_monthly",
        "periods[1].period",
        "periods[1].amount",
        "periods[1].income_basis_monthly",
    }
    assert all(check.status is FieldStatus.OK for check in result.fields.values())
    assert all(check.reasons == () for check in result.fields.values())


def test_failed_fields_are_removed_from_the_payload() -> None:
    result = run(KELA, {"periods[0].amount": money(41231), "decision_date": "2026-09-13"})
    assert result.payload.periods[0].amount is None
    assert result.payload.decision_date is None
    assert result.payload.periods[1].amount is not None
    assert result.payload.sent_date == date(2026, 9, 15)


def test_sum_rule_failure_removes_every_amount_it_read() -> None:
    result = run(PAYSLIP, {"net": money(98593)}, (("985,92", "985,93"),))
    payload = result.payload
    assert isinstance(payload, PayslipExtraction)
    assert payload.gross is None and payload.net is None
    assert all(deduction.amount is None for deduction in payload.deductions)
    assert all(deduction.kind is not None for deduction in payload.deductions)


def test_result_quotes_no_value() -> None:
    result = run(
        KELA,
        {"periods[0].amount": money(41231), "appeal.recipient": "Kela, PL 50, 00601 Helsinki"},
    )
    shown = repr(result) + repr(dict(result.fields)) + str(result)
    for value in ("412", "41231", "PL 50", "Helsinki", "2026", "housing", "Kela,"):
        assert value not in shown


def test_spec_of_another_type_is_refused() -> None:
    extraction = EXTRACTION_MODELS[INVOICE].model_validate(sample(INVOICE))
    with pytest.raises(ValueError, match="kela_decision"):
        validate_extraction(SPECS[KELA], extraction, TEXTS[INVOICE], RECEIVED)


def test_rule_mixing_two_lists_is_refused() -> None:
    raw = SPECS[REGISTER].model_dump(by_alias=True)
    raw["rules"] = [
        {"rule": "date_order", "earlier": "entries[].payment_date", "later": "periods[].start"}
    ]
    spec = DocumentSpec.model_validate(copy.deepcopy(raw))
    extraction = EXTRACTION_MODELS[REGISTER].model_validate(sample(REGISTER))
    with pytest.raises(ValueError, match="two lists"):
        validate_extraction(spec, extraction, TEXTS[REGISTER], RECEIVED)


# --- Parsing the text ----------------------------------------------------------------------------

AMOUNT_CASES = [
    ("1 234,56 €", {123456}),
    ("1234,56", {123456}),
    ("1.234,56", {123456}),
    ("1\u202f234,56", {123456}),
    ("1\n234,56", {123456}),
    ("1 234,\n56 €", {123456}),
    ("0,50", {50}),
    ("1 234 €", {123400}),
    ("1 234,-", {123400}),
    ("650 euroa ja 25 EUR", {65000, 2500}),
    ("vuonna 2026 maksettiin", set()),
    ("1,234", set()),
    ("23.10.2026", set()),
    ("kohdat 12 ja 34,00 €", {3400}),
    ("15.9.2026 1 234,56 €", {123456}),
    ("-120,00", {12000}),
    ("pykälät 9, 10 ja 11", set()),
    ("kohdat 3, 15 ja 20", set()),
    ("Ennakonpidätys 10,00 % 120,00", {12000}),
    ("Tunnit 37,50 h", set()),
    ("Liite 2 E", set()),
    ("650 e/kk", {65000}),
]


@pytest.mark.parametrize(("text", "expected"), AMOUNT_CASES)
def test_amounts_in(text: str, expected: set[int]) -> None:
    assert amounts_in(text) == expected


DATE_CASES = [
    ("23.10.2026", {date(2026, 10, 23)}),
    ("23.10.26", {date(2026, 10, 23)}),
    ("01.02.2026", {date(2026, 2, 1)}),
    ("1. 2. 2026", {date(2026, 2, 1)}),
    ("2026-10-23", {date(2026, 10, 23)}),
    ("23. lokakuuta 2026", {date(2026, 10, 23)}),
    ("23 oktober 2026", {date(2026, 10, 23)}),
    ("1.8.\u201331.8.2026", {date(2026, 8, 1), date(2026, 8, 31)}),
    ("1.\u201331.8.2026", {date(2026, 8, 1), date(2026, 8, 31)}),
    ("1.12.\u201331.1.2027", {date(2026, 12, 1), date(2027, 1, 31)}),
    ("31.2.2026", set()),
    ("140392-937D", set()),
    ("Sivu 1. 2. 10.", set()),
    ("1 234,56", set()),
]


@pytest.mark.parametrize(("text", "expected"), DATE_CASES)
def test_dates_in(text: str, expected: set[date]) -> None:
    assert dates_in(text) == expected


# --- Properties ----------------------------------------------------------------------------------

_SEPARATORS = (" ", "\u00a0", "\u202f", "\n")
# Filler without digits: text around an amount, as in a letter. No `h`: `0,00 h` is hours.
_WORDS = st.text(alphabet="abcdefgijklmnopqrstuvwxyzäöåABC.:;()\u2013€", min_size=1, max_size=12)
_CENTS = st.integers(min_value=0, max_value=1_000_000_000)


@st.composite
def finnish_amount(draw: st.DrawFn, cents: int) -> str:
    """One way a Finnish document prints the amount."""
    euros, rest = divmod(cents, 100)
    digits = str(euros)
    groups = [digits[max(0, end - 3) : end] for end in range(len(digits), 0, -3)][::-1]
    joiner = draw(st.sampled_from((*_SEPARATORS, ".", "")))
    whole = joiner.join(groups)
    forms = [f"{whole},{rest:02d}", f"{whole},{rest:02d} €", f"{whole},\n{rest:02d}"]
    if rest == 0:
        forms += [f"{whole} €", f"{whole} euroa", f"{whole},-", f"{whole} EUR"]
    return draw(st.sampled_from(forms))


@st.composite
def text_with_amounts(draw: st.DrawFn, amounts: list[int]) -> str:
    parts = [draw(_WORDS)]
    for cents in amounts:
        parts += [draw(finnish_amount(cents)), draw(_WORDS)]
    separators = [draw(st.sampled_from(_SEPARATORS)) for _ in parts]
    return "".join(sep + part for sep, part in zip(separators, parts, strict=True))


@given(data=st.data(), target=_CENTS, others=st.lists(_CENTS, max_size=5))
def test_property_finnish_amount_is_found(
    data: st.DataObject, target: int, others: list[int]
) -> None:
    position = data.draw(st.integers(min_value=0, max_value=len(others)))
    amounts = [*others[:position], target, *others[position:]]
    text = data.draw(text_with_amounts(amounts))
    assert target in amounts_in(text)


@given(data=st.data(), target=_CENTS, others=st.lists(_CENTS, max_size=5))
def test_property_absent_amount_is_never_grounded(
    data: st.DataObject, target: int, others: list[int]
) -> None:
    others = [cents for cents in others if cents != target]
    text = data.draw(text_with_amounts(others))
    assert target not in amounts_in(text)
    extraction = PayslipExtraction.model_validate(
        {**sample(PAYSLIP), "gross": money(max(target, 1))}
    )
    if max(target, 1) not in others:
        result = validate_extraction(SPECS[PAYSLIP], extraction, text, RECEIVED)
        assert ReasonCode.NOT_IN_TEXT in result.fields["gross"].reasons
