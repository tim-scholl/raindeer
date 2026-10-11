"""Payslip: employer letterhead, employee block, earnings and deductions tables, net pay."""

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.domain.extraction.payslip import DeductionKind, PayslipExtraction
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import MISSING, format_date, format_money, format_period
from raindeer.evals.documents.layout import (
    BOLD,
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


class EarningRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    basis: str
    amount: Money


class PayslipLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Sum to the gross pay; the payslip prints them above the total.
    earnings: list[EarningRow]
    # One per deduction: the rate or base printed next to it.
    deduction_bases: list[str]
    # Labels for deductions of kind `other`, in order.
    other_labels: list[str] = []
    tax_card: str


_DEDUCTION_LABELS = {
    DeductionKind.WITHHOLDING_TAX: "Ennakonpidätys",
    DeductionKind.PENSION: "Työeläkemaksu (TyEL)",
    DeductionKind.UNEMPLOYMENT_INSURANCE: "Työttömyysvakuutusmaksu",
    DeductionKind.HEALTH_INSURANCE: "Sairausvakuutuksen päivärahamaksu",
}


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: payslips are rendered in Finnish only")
    values = PayslipExtraction.model_validate(source.values)
    layout = PayslipLayout.model_validate(source.layout)
    _check(source, values, layout)
    employer = source.party("employer")
    employee = source.party("employee")
    width = 170 * mm

    info = []
    if employee.hetu:
        info.append(("Henkilötunnus", employee.hetu))
    if values.pay_period is not None:
        info.append(("Palkkakausi", format_period(values.pay_period, "fi")))
    if values.payment_date is not None:
        info.append(("Maksupäivä", format_date(values.payment_date, "fi")))
    if employee.iban:
        info.append(("Tilinumero", employee.iban))
    info.append(("Verokortti", layout.tax_card))

    earnings = [[row.label, row.basis, format_money(row.amount, "fi")] for row in layout.earnings]
    if values.gross is not None:
        earnings.append(["Bruttopalkka yhteensä", "", format_money(values.gross, "fi")])

    other_labels = iter(layout.other_labels)
    deductions = []
    for deduction, basis in zip(values.deductions, layout.deduction_bases, strict=True):
        if deduction.kind is DeductionKind.OTHER:
            label = next(other_labels)
        else:
            label = _DEDUCTION_LABELS[deduction.kind] if deduction.kind else MISSING
        amount = format_money(deduction.amount, "fi") if deduction.amount else MISSING
        deductions.append([label, basis, amount])

    employer_lines = address_lines(employer)[1:]
    if employer.phone:
        employer_lines.append(f"Puh. {employer.phone}")
    flowables: list[Flowable] = [
        columns(
            [text(employer.name, LOGO), lines(employer_lines, SMALL)],
            [text("PALKKALASKELMA", TITLE)],
            (110 * mm, 60 * mm),
        ),
        space(8),
        columns(
            [lines(address_lines(employee))],
            [key_values(info, (28 * mm, 52 * mm))],
            (80 * mm, 90 * mm),
        ),
        space(8),
        grid(
            ["Palkkalaji", "Peruste", "Määrä"],
            earnings,
            [width * 0.45, width * 0.3, width * 0.25],
            [2],
        ),
        space(4),
        grid(
            ["Vähennys", "Peruste", "Määrä"],
            deductions,
            [width * 0.45, width * 0.3, width * 0.25],
            [2],
        ),
        space(4),
    ]
    if values.net is not None:
        flowables.append(
            key_values([("Nettopalkka", format_money(values.net, "fi"))], (40 * mm, 40 * mm))
        )
    flowables += [space(6), text("Maksetaan tilille palkanmaksupäivänä.", BOLD)]
    return Document(flowables=flowables, language="fi", title=source.id)


def _check(source: Source, values: PayslipExtraction, layout: PayslipLayout) -> None:
    earned = sum(row.amount.cents for row in layout.earnings)
    if values.gross is None or earned != values.gross.cents:
        raise SourceError(f"{source.id}: the earnings rows must add up to the gross pay")
    if len(layout.deduction_bases) != len(values.deductions):
        raise SourceError(f"{source.id}: one deduction basis per deduction")
    others = sum(1 for d in values.deductions if d.kind is DeductionKind.OTHER)
    if len(layout.other_labels) != others:
        raise SourceError(f"{source.id}: one label per deduction of kind other")
    if values.net is None:
        return
    deducted = sum(d.amount.cents for d in values.deductions if d.amount is not None)
    adds_up = values.net.cents == values.gross.cents - deducted
    if adds_up == (HardCase.NET_MISPRINT in source.hard_cases):
        raise SourceError(f"{source.id}: the net pay adds up exactly when there's no misprint")
