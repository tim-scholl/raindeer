"""Payslip after the reference set (task 3.3a): employer with business id, employee block with
role and contract, earnings and deductions with base, rate and amount, net pay, year to date.

Deduction amounts follow from the gross pay and the printed rates (checked here); only a
`net_misprint` payslip breaks the arithmetic, and only in the net pay.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.domain.extraction.payslip import DeductionKind, PayslipExtraction
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import (
    MISSING,
    SPACED_HYPHEN,
    format_amount,
    format_date,
    format_money,
    format_period,
)
from raindeer.evals.documents.layout import (
    BOLD,
    HEADING,
    LOGO,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    grid,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import HardCase, Source, SourceError


class _Layout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EarningRow(_Layout):
    label: str
    # As printed: "58,00 h", "1 kk".
    quantity: str
    unit_price: str
    amount: Money


class YearToDate(_Layout):
    """Totals paid by this employer this year, up to this payment."""

    start: date
    end: date
    gross: Money
    withholding: Money
    # As printed, e.g. "118,00 h"; None for a monthly salary.
    hours: str | None = None


class PayslipLayout(_Layout):
    business_id: str
    role: str
    # As printed, e.g. "Määräaikainen 1.7.2026 - 31.12.2026".
    contract: str
    # Sum to the gross pay; the payslip prints them above the total.
    earnings: list[EarningRow]
    # Per cent of the gross pay, one per deduction.
    deduction_rates: list[Decimal]
    # Labels for deductions of kind `other`, in order.
    other_labels: list[str] = []
    tax_card: str
    year_to_date: YearToDate


_DEDUCTION_LABELS = {
    DeductionKind.WITHHOLDING_TAX: "Ennakonpidätys",
    DeductionKind.PENSION: "Työntekijän eläkevakuutusmaksu (TyEL)",
    DeductionKind.UNEMPLOYMENT_INSURANCE: "Työttömyysvakuutusmaksu",
    DeductionKind.HEALTH_INSURANCE: "Sairausvakuutuksen päivärahamaksu",
}


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: payslips are rendered in Finnish only")
    values = PayslipExtraction.model_validate(source.values)
    layout = PayslipLayout.model_validate(source.layout)
    gross = _check(source, values, layout)
    employer = source.party("employer")
    employee = source.party("employee")
    width = 170 * mm

    info = [("Työntekijä", employee.name)]
    if employee.hetu:
        info.append(("Henkilötunnus", employee.hetu))
    info += [("Tehtävä", layout.role), ("Työsuhde", layout.contract)]
    if values.pay_period is not None:
        info.append(("Palkkakausi", format_period(values.pay_period, "fi", SPACED_HYPHEN)))
    if values.payment_date is not None:
        info.append(("Maksupäivä", format_date(values.payment_date, "fi")))
    if employee.iban:
        info.append(("Tilinumero", employee.iban))
    info.append(("Verokortti", layout.tax_card))

    employer_lines = [f"Y-tunnus {layout.business_id}", *address_lines(employer)[1:]]
    if employer.phone:
        employer_lines.append(f"Puh. {employer.phone}")
    title: list[Flowable] = [text("PALKKALASKELMA", TITLE)]
    if values.payment_date is not None:
        title.append(text(f"Maksupäivä {format_date(values.payment_date, 'fi')}"))

    flowables: list[Flowable] = [
        columns(
            [text(employer.name, LOGO), lines(employer_lines, SMALL)],
            title,
            (110 * mm, 60 * mm),
        ),
        space(8),
        columns(
            [lines(address_lines(employee))],
            [key_values(info, (28 * mm, 62 * mm))],
            (80 * mm, 90 * mm),
        ),
        text("Palkanosat", HEADING),
        _earnings(layout, gross, width),
        text("Vähennykset", HEADING),
        _deductions(values, layout, gross, width),
        space(4),
    ]
    if values.net is not None:
        flowables.append(
            text(f"Maksetaan tilille (nettopalkka) {format_money(values.net, 'fi')}", BOLD)
        )
    flowables += [*_year_to_date(layout.year_to_date, width), space(6)]
    flowables.append(text("Palkkatiedot on ilmoitettu tulorekisteriin.", SMALL))
    return Document(flowables=flowables, language="fi", title=source.id)


def _earnings(layout: PayslipLayout, gross: Money, width: float) -> Flowable:
    rows = [
        [row.label, row.quantity, row.unit_price, format_money(row.amount, "fi")]
        for row in layout.earnings
    ]
    rows.append(["Bruttopalkka", "", "", format_money(gross, "fi")])
    widths = [width * 0.4, width * 0.2, width * 0.2, width * 0.2]
    return grid(["Palkkalaji", "Määrä", "Yksikköhinta", "Yhteensä"], rows, widths, [1, 2, 3])


def _deductions(
    values: PayslipExtraction, layout: PayslipLayout, gross: Money, width: float
) -> Flowable:
    other_labels = iter(layout.other_labels)
    rows = []
    for deduction, rate in zip(values.deductions, layout.deduction_rates, strict=True):
        if deduction.kind is DeductionKind.OTHER:
            label = next(other_labels)
        else:
            label = _DEDUCTION_LABELS[deduction.kind] if deduction.kind else MISSING
        amount = format_money(deduction.amount, "fi") if deduction.amount else MISSING
        rows.append([label, format_amount(gross), _format_rate(rate), amount])
    deducted = sum(d.amount.cents for d in values.deductions if d.amount is not None)
    total = format_money(Money.model_validate({"cents": deducted}), "fi")
    rows.append(["Vähennykset yhteensä", "", "", total])
    widths = [width * 0.45, width * 0.2, width * 0.15, width * 0.2]
    return grid(["Vähennys", "Peruste", "%", "Yhteensä"], rows, widths, [1, 2, 3])


def _year_to_date(ytd: YearToDate, width: float) -> list[Flowable]:
    period = f"{format_date(ytd.start, 'fi')}{SPACED_HYPHEN}{format_date(ytd.end, 'fi')}"
    rows = [
        ["Bruttopalkka", format_money(ytd.gross, "fi")],
        ["Ennakonpidätys", format_money(ytd.withholding, "fi")],
    ]
    if ytd.hours is not None:
        rows.append(["Tehdyt tunnit", ytd.hours])
    return [
        text(f"Kertymät tältä työnantajalta {period}", HEADING),
        grid(["Kertymä", "Yhteensä"], rows, [width * 0.45, width * 0.2], [1]),
    ]


def _format_rate(rate: Decimal) -> str:
    # With the sign, so grounding doesn't take a rate for an amount (task 3.6 skips `%`).
    return f"{rate:.2f} %".replace(".", ",")


def _check(source: Source, values: PayslipExtraction, layout: PayslipLayout) -> Money:
    """Raise unless the layout and the values agree; returns the gross pay."""
    gross = values.gross
    earned = sum(row.amount.cents for row in layout.earnings)
    if gross is None or earned != gross.cents:
        raise SourceError(f"{source.id}: the earnings rows must add up to the gross pay")
    if len(layout.deduction_rates) != len(values.deductions):
        raise SourceError(f"{source.id}: one deduction rate per deduction")
    others = sum(1 for d in values.deductions if d.kind is DeductionKind.OTHER)
    if len(layout.other_labels) != others:
        raise SourceError(f"{source.id}: one label per deduction of kind other")
    for deduction, rate in zip(values.deductions, layout.deduction_rates, strict=True):
        expected = (Decimal(gross.cents) * rate / 100).quantize(Decimal(1), ROUND_HALF_UP)
        if deduction.amount is not None and deduction.amount.cents != expected:
            raise SourceError(f"{source.id}: {deduction.kind} isn't {rate} % of the gross pay")
    ytd = layout.year_to_date
    if ytd.start > ytd.end or ytd.gross.cents < gross.cents:
        raise SourceError(f"{source.id}: the year to date must cover this payment")
    if (ytd.gross.cents != gross.cents) != (HardCase.YTD_TOTALS in source.hard_cases):
        raise SourceError(
            f"{source.id}: the year to date differs from the month only for ytd_totals"
        )
    if values.net is None:
        return gross
    deducted = sum(d.amount.cents for d in values.deductions if d.amount is not None)
    adds_up = values.net.cents == gross.cents - deducted
    if adds_up == (HardCase.NET_MISPRINT in source.hard_cases):
        raise SourceError(f"{source.id}: the net pay adds up exactly when there's no misprint")
    return gross
