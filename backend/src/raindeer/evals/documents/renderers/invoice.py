"""Invoice: issuer letterhead, recipient address, invoice details, line items, total due.

The `amount_line_break` hard case prints the total with a line break at the thousands
separator, as a narrow cell would wrap it; the invoice then shows the total nowhere else.
"""

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph

from raindeer.domain.extraction.invoice import InvoiceExtraction
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import format_date, format_money
from raindeer.evals.documents.layout import (
    BOLD,
    LOGO,
    RIGHT,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    contact_lines,
    grid,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import HardCase, Source, SourceError

# The IBAN goes in the details box, not under the letterhead.
_CONTACT_LABELS = {"phone": "Puh.", "email": "Sähköposti"}


class InvoiceLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str
    amount: Money


class InvoiceLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    invoice_number: str
    reference: str
    business_id: str
    # Sum to the amount due; the descriptions carry the category's grounding term.
    items: list[InvoiceLine]
    note: str


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: invoices are rendered in Finnish only")
    values = InvoiceExtraction.model_validate(source.values)
    layout = InvoiceLayout.model_validate(source.layout)
    if (
        values.amount_due is None
        or sum(i.amount.cents for i in layout.items) != values.amount_due.cents
    ):
        raise SourceError(f"{source.id}: the items must add up to the amount due")
    split = HardCase.AMOUNT_LINE_BREAK in source.hard_cases
    if split and values.amount_due.cents < 100_000:
        raise SourceError(f"{source.id}: a split amount needs a thousands separator")
    issuer = source.party("issuer")
    recipient = source.party("recipient")
    width = 170 * mm

    details = []
    if values.invoice_date is not None:
        details.append(("Laskun päivämäärä", format_date(values.invoice_date, "fi")))
    details.append(("Laskun numero", layout.invoice_number))
    if values.due_date is not None:
        details.append(("Eräpäivä", format_date(values.due_date, "fi")))
    details.append(("Viitenumero", layout.reference))
    if issuer.iban:
        details.append(("Saajan tilinumero", issuer.iban))

    issuer_lines = [*address_lines(issuer)[1:], f"Y-tunnus {layout.business_id}"]
    issuer_lines += contact_lines(issuer, _CONTACT_LABELS)
    items = [[item.description, format_money(item.amount, "fi")] for item in layout.items]
    flowables: list[Flowable] = [
        columns(
            [text(values.issuer or issuer.name, LOGO), lines(issuer_lines, SMALL)],
            [text("LASKU", TITLE), key_values(details, (38 * mm, 42 * mm))],
            (90 * mm, 80 * mm),
        ),
        space(6),
        lines(address_lines(recipient)),
        space(10),
        grid(["Erittely", "Summa"], items, [width * 0.75, width * 0.25], right_aligned=[1]),
        space(4),
        columns(
            [text("Maksettava yhteensä", BOLD)],
            [_total(values.amount_due, split)],
            (width - 22 * mm, 22 * mm),
        ),
        space(6),
        text(layout.note, SMALL),
    ]
    return Document(flowables=flowables, language="fi", title=source.id)


def _total(amount: Money, split: bool) -> Paragraph:
    printed = format_money(amount, "fi")
    if split:
        thousands, rest = printed.split(" ", 1)
        return Paragraph(f"<b>{thousands}<br/>{rest}</b>", RIGHT)
    return Paragraph(f"<b>{printed}</b>", RIGHT)
