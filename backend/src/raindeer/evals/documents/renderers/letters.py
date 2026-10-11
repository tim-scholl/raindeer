"""Documents intake doesn't extract: a letter (employment services, unrelated mail) and a receipt.

They exist for classification (ADR-0016: classified, not extracted) and redaction recall, so
their layouts are generic.
"""

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.evals.documents.layout import (
    BOLD,
    BOLD_RIGHT,
    LOGO,
    RECEIPT_PAGE,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    contact_lines,
    grid,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError

_CONTACT_LABELS = {"phone": "Puh.", "email": "Sähköposti", "iban": "Tilinumero"}


class LetterTable(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    header: list[str]
    rows: list[list[str]]


class LetterLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    date_line: str
    title: str
    paragraphs: list[str]
    table: LetterTable | None = None
    # A person to contact, printed with phone and email under this heading.
    contact_heading: str | None = None
    closing: list[str]


class ReceiptLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    business_id: str
    timestamp: str
    items: list[tuple[str, str]]
    total: str
    payment: list[str]
    loyalty_label: str
    footer: str


def render_letter(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: letters are rendered in Finnish only")
    layout = LetterLayout.model_validate(source.layout)
    sender = source.party("sender")
    recipient = source.party("recipient")
    width = 170 * mm

    flowables: list[Flowable] = [
        columns(
            [text(sender.name, LOGO), lines(address_lines(sender)[1:], SMALL)],
            [text(layout.date_line)],
            (120 * mm, 50 * mm),
        ),
        space(8),
        lines(address_lines(recipient)),
        space(10),
        text(layout.title, TITLE),
        *[text(paragraph) for paragraph in layout.paragraphs],
    ]
    if layout.table is not None:
        count = len(layout.table.header)
        flowables += [
            space(2),
            grid(layout.table.header, layout.table.rows, [width / count] * count),
            space(4),
        ]
    if layout.contact_heading is not None:
        contact = source.party("contact")
        flowables += [
            text(layout.contact_heading, BOLD),
            lines([contact.name, *contact_lines(contact, _CONTACT_LABELS)]),
        ]
    flowables += [space(6), lines(layout.closing)]
    return Document(flowables=flowables, language="fi", title=source.id)


def render_receipt(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: receipts are rendered in Finnish only")
    layout = ReceiptLayout.model_validate(source.layout)
    shop = source.party("shop")
    customer = source.party("customer")
    width = RECEIPT_PAGE.frame_width

    flowables: list[Flowable] = [
        text(shop.name, BOLD),
        lines([*address_lines(shop)[1:], f"Y-tunnus {layout.business_id}"], SMALL),
        space(3),
        text(layout.timestamp, SMALL),
        space(2),
        grid(["Tuote", "EUR"], layout.items, [width * 0.7, width * 0.3], [1], SMALL),
        space(2),
        columns(
            [text("YHTEENSÄ", BOLD)], [text(layout.total, BOLD_RIGHT)], (width * 0.6, width * 0.4)
        ),
        space(2),
        lines(layout.payment, SMALL),
        space(2),
        text(f"{layout.loyalty_label} {customer.name}", SMALL),
        space(3),
        text(layout.footer, SMALL),
    ]
    return Document(flowables=flowables, page=RECEIPT_PAGE, language="fi", title=source.id)
