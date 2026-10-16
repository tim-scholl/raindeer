"""Incomes Register extract after the official "Raportti tulonsaajalle" template (task 3.3c).

A cover with the recipient and the period, then the payments per section, payer and month:
wages with the template's eight rows per payment and a month total, without an earning period;
benefits with their earning period in the row. Reference: the co-developer's reports 10b and
16b (branch `demo-docs`). Their benefits section is assumed (the template shows wages only),
and the section for other income is ours (owner, 2026-10-14). Amounts print without the euro
sign, as in the template.

`render_restyled` prints the same text in the co-developer's visual style (task 3.3d): blue
headings, a centred cover with a grey box, shaded table heads and month rows, striped rows,
a TEST watermark, page numbers `n(m)` after the cover. The eval compares the two designs on the
same golden values.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, time
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from xml.sax.saxutils import escape

from pydantic import BaseModel, ConfigDict
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, PageBreak, Paragraph, Table, TableStyle

from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.extraction.incomes_register_extract import (
    IncomesRegisterExtraction,
    IncomeType,
)
from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import format_amount, format_date, format_period
from raindeer.evals.documents.layout import (
    BOLD,
    HEADING,
    LOGO,
    RIGHT,
    SMALL,
    TITLE,
    Document,
    PageDecorator,
    PageSetup,
    columns,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError

# Employee rates as on the payslips (task 3.3a); illustrative, not checked.
_PENSION_RATE = Decimal("7.30")
_UNEMPLOYMENT_RATE = Decimal("0.89")

_SECTIONS = (
    (IncomeType.WAGES, "Maksetut palkat"),
    (IncomeType.BENEFIT, "Maksetut etuudet"),
    (IncomeType.OTHER, "Muut maksetut tulot"),
)
_MONTHS = (
    "Tammikuu",
    "Helmikuu",
    "Maaliskuu",
    "Huhtikuu",
    "Toukokuu",
    "Kesäkuu",
    "Heinäkuu",
    "Elokuu",
    "Syyskuu",
    "Lokakuu",
    "Marraskuu",
    "Joulukuu",
)
# A wage payment's rows that carry the gross: the paid amount and the insurance bases.
_WAGE_BASES = (
    "Suoritukset yhteensä",
    "Työeläkevakuutusmaksun perusteena olevat tulot",
    "Työtapaturma- ja ammattitautivakuutusmaksun perusteena olevat tulot",
    "Työttömyysvakuutusmaksun perusteena olevat tulot",
    "Sairausvakuutusmaksun perusteena olevat tulot",
)
_PENSION = "Työntekijän työeläkevakuutusmaksut"
_UNEMPLOYMENT = "Työntekijän työttömyysvakuutusmaksut"
_WITHHOLDING = "Ennakonpidätykset"
_MONTH_TOTAL = "Kuukausi yhteensä"


class PayerLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    business_id: str | None = None
    # Withheld from this payer's wages, % of the gross; its payslips print the same rate.
    withholding_rate: Decimal | None = None


class EntryLayout(BaseModel):
    """One per golden entry. Wages print the template's rows and leave both unset."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # The row's income type for a benefit or other income ("Opintoraha").
    label: str | None = None
    withholding: Money | None = None


class IncomesRegisterLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    printed: date
    printed_time: time
    payers: dict[str, PayerLayout]
    entries: list[EntryLayout]


@dataclass(frozen=True)
class _Entry:
    payer: str
    income_type: IncomeType
    payment_date: date
    earning_period: ExtractedPeriod | None
    gross: Money
    layout: EntryLayout


# A printed row: the income or payment type and its amount in cents.
_Row = tuple[str, int]

# The second design's palette, after the co-developer's reports.
_BLUE = colors.HexColor("#2E4A7A")
_ACCENT = colors.HexColor("#8DC3DB")
_GREY = colors.HexColor("#8A8F96")
_SHADE = colors.HexColor("#E4E9EF")
_STRIPE = colors.HexColor("#F3F5F8")
_WATERMARK = colors.HexColor("#EDEDED")
_BLUE_HEADING = ParagraphStyle(
    "register-blue-heading", parent=HEADING, textColor=_BLUE, fontSize=14, leading=18
)
_BLUE_BOLD = ParagraphStyle(
    "register-blue-bold", parent=BOLD, textColor=_BLUE, fontSize=11, leading=14
)


def render(source: Source) -> Document:
    return _render(source, restyled=False)


def render_restyled(source: Source) -> Document:
    """The same text in the second design (task 3.3d)."""
    return _render(source, restyled=True)


def _render(source: Source, restyled: bool) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: the extract is rendered in Finnish only")
    values = IncomesRegisterExtraction.model_validate(source.values)
    layout = IncomesRegisterLayout.model_validate(source.layout)
    period = values.reporting_period
    if period is None or period.start is None or period.end is None:
        raise SourceError(f"{source.id}: the extract prints a reporting period with both dates")
    entries = _entries(source, values, layout)

    flowables = (
        _restyled_cover(source, layout, period) if restyled else _cover(source, layout, period)
    )
    for income_type, heading in _SECTIONS:
        section = [e for e in entries if e.income_type is income_type]
        if not section:
            continue
        flowables.append(text(heading, _BLUE_HEADING if restyled else HEADING))
        for payer, paid in groupby(section, key=lambda e: e.payer):
            business_id = layout.payers[payer].business_id
            name = f"{payer}, {business_id}" if business_id else payer
            flowables.append(text(f"Maksaja: {name}", _BLUE_BOLD if restyled else BOLD))
            flowables.append(_payer_table(list(paid), layout.payers[payer], restyled))
            flowables.append(space(4))

    head = f"Aikaväli: {format_period(period, 'fi', '-')}"
    if restyled:
        return Document(
            flowables=flowables, language="fi", title=source.id, decorate=_decorate(head)
        )
    return Document(
        flowables=flowables,
        language="fi",
        title=source.id,
        running_head=f"Tulorekisteriote {head}",
    )


def _entries(
    source: Source, values: IncomesRegisterExtraction, layout: IncomesRegisterLayout
) -> list[_Entry]:
    """The golden entries with their layout, checked to be complete and in the printed order."""
    if len(layout.entries) != len(values.entries):
        raise SourceError(f"{source.id}: one layout entry per entry")
    entries = []
    for value, row in zip(values.entries, layout.entries, strict=True):
        if value.payer is None or value.income_type is None or value.payment_date is None:
            raise SourceError(f"{source.id}: every printed entry has payer, type and date")
        if value.gross is None:
            raise SourceError(f"{source.id}: every printed entry has an amount")
        payer = layout.payers.get(value.payer)
        if payer is None:
            raise SourceError(f"{source.id}: no layout for payer {value.payer!r}")
        if value.income_type is IncomeType.WAGES:
            # The template prints wages by payment date only.
            if value.earning_period is not None or row != EntryLayout():
                raise SourceError(f"{source.id}: wages print no earning period, label or tax")
            if payer.withholding_rate is None:
                raise SourceError(f"{source.id}: {value.payer} pays wages without a tax rate")
        elif row.label is None or row.withholding is None:
            raise SourceError(f"{source.id}: a benefit or other income needs label and tax")
        entries.append(
            _Entry(
                value.payer,
                value.income_type,
                value.payment_date,
                value.earning_period,
                value.gross,
                row,
            )
        )

    types = [income_type for income_type, _ in _SECTIONS]
    payers = list(dict.fromkeys(e.payer for e in entries))
    keys = [(types.index(e.income_type), payers.index(e.payer), e.payment_date) for e in entries]
    if keys != sorted(keys):
        raise SourceError(f"{source.id}: list entries in the printed order")
    wages = [(e.payer, e.payment_date) for e in entries if e.income_type is IncomeType.WAGES]
    if len(wages) != len(set(wages)):
        raise SourceError(f"{source.id}: one wage entry per payer and payment date")
    if set(layout.payers) != set(payers):
        raise SourceError(f"{source.id}: a payer layout for each payer, and only for those")
    return entries


def _cover(
    source: Source, layout: IncomesRegisterLayout, period: ExtractedPeriod
) -> list[Flowable]:
    person = source.party("person")
    if person.hetu is None:
        raise SourceError(f"{source.id}: the recipient is identified by henkilötunnus")
    printed_time = f"klo {layout.printed_time.hour}.{layout.printed_time.minute:02d}"
    return [
        columns(
            [text("Raportti tulonsaajalle", TITLE)],
            [lines([format_date(layout.printed, "fi"), printed_time], RIGHT)],
            (120 * mm, 50 * mm),
        ),
        space(12),
        text("TULOREKISTERI", LOGO),
        space(4),
        text("TULOREKISTERIOTE", HEADING),
        lines(
            [
                f"Tulonsaaja: {person.name}",
                f"Tunniste {person.hetu}",
                "Maakoodi: FI Suomi",
                "Tunnisteen tyyppi: Henkilötunnus (suomalainen)",
                f"Aikaväli: {format_period(period, 'fi')}",
            ]
        ),
        PageBreak(),
    ]


def _restyled_cover(
    source: Source, layout: IncomesRegisterLayout, period: ExtractedPeriod
) -> list[Flowable]:
    """The cover's text in the second design: centred titles, the fields in a grey box."""
    person = source.party("person")
    if person.hetu is None:
        raise SourceError(f"{source.id}: the recipient is identified by henkilötunnus")
    printed_time = f"klo {layout.printed_time.hour}.{layout.printed_time.minute:02d}"
    title = ParagraphStyle("register-cover-title", parent=_BLUE_BOLD, leftIndent=3 * mm)
    stamp = ParagraphStyle("register-cover-stamp", parent=RIGHT, textColor=_GREY)
    big = ParagraphStyle(
        "register-cover-big",
        parent=LOGO,
        fontSize=34,
        leading=40,
        textColor=_BLUE,
        alignment=TA_CENTER,
    )
    sub = ParagraphStyle(
        "register-cover-sub", parent=_BLUE_HEADING, fontSize=16, leading=20, alignment=TA_CENTER
    )
    field = ParagraphStyle("register-cover-field", parent=BOLD, alignment=TA_CENTER, leading=20)
    fields = [
        ("Tulonsaaja:", person.name),
        ("Tunniste", person.hetu),
        ("Maakoodi:", "FI Suomi"),
        ("Tunnisteen tyyppi:", "Henkilötunnus (suomalainen)"),
        ("Aikaväli:", format_period(period, "fi")),
    ]
    rows = [
        [Paragraph(f'<font color="#2E4A7A">{escape(label)}</font> {escape(value)}', field)]
        for label, value in fields
    ]
    box = Table(rows, colWidths=[170 * mm])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _SHADE),
                ("TOPPADDING", (0, 0), (0, 0), 14),
                ("BOTTOMPADDING", (0, -1), (0, -1), 14),
            ]
        )
    )
    return [
        columns(
            [text("Raportti tulonsaajalle", title)],
            [lines([format_date(layout.printed, "fi"), printed_time], stamp)],
            (120 * mm, 50 * mm),
        ),
        space(85),
        text("TULOREKISTERI", big),
        space(10),
        text("TULOREKISTERIOTE", sub),
        space(25),
        box,
        PageBreak(),
    ]


def _decorate(head: str) -> PageDecorator:
    """Watermark, footer band and, after the cover, the split running head and `n(m)`."""

    def draw(canvas: Canvas, page: PageSetup, number: int, count: int) -> None:
        width, height = page.size
        canvas.saveState()
        canvas.setFillColor(_WATERMARK)
        canvas.setFont("Helvetica-Bold", 150)
        canvas.translate(width / 2, height / 2)
        canvas.rotate(40)
        canvas.drawCentredString(0, -50, "TEST")
        canvas.restoreState()

        band = page.margin * 0.7
        for index, color in enumerate((_BLUE, _GREY, _ACCENT)):
            canvas.setFillColor(color)
            canvas.rect(page.margin + index * 14 * mm, band, 12 * mm, 1.6 * mm, stroke=0, fill=1)
        canvas.setStrokeColor(_SHADE)
        canvas.setLineWidth(1.6 * mm)
        canvas.line(page.margin + 42 * mm, band + 0.8 * mm, width - page.margin, band + 0.8 * mm)

        top = height - page.margin * 0.8
        canvas.setFillColor(_ACCENT)
        if number == 1:
            # Beside the cover's title, which the flowables print.
            canvas.rect(
                page.margin - 3 * mm,
                height - page.margin - 10 * mm,
                1.6 * mm,
                10 * mm,
                stroke=0,
                fill=1,
            )
            return
        canvas.rect(page.margin, top - 1.5 * mm, 1.6 * mm, 6 * mm, stroke=0, fill=1)
        canvas.setFillColor(_BLUE)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(page.margin + 4 * mm, top, "Tulorekisteriote")
        canvas.setFillColor(_GREY)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(width - page.margin, top, head)
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(width - page.margin, top - 4.5 * mm, f"{number - 1}({count - 1})")

    return draw


def _share(gross: Money, rate: Decimal) -> int:
    return int((Decimal(gross.cents) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _payment_rows(payment: Sequence[_Entry], payer: PayerLayout) -> list[_Row]:
    """A wage payment's eight rows, or a benefit payment's rows and the tax withheld."""
    first = payment[0]
    if first.income_type is IncomeType.WAGES:
        rate = payer.withholding_rate
        if rate is None:
            raise SourceError(f"{first.payer} pays wages without a tax rate")
        gross = first.gross
        return [(label, gross.cents) for label in _WAGE_BASES] + [
            (_PENSION, _share(gross, _PENSION_RATE)),
            (_UNEMPLOYMENT, _share(gross, _UNEMPLOYMENT_RATE)),
            (_WITHHOLDING, _share(gross, rate)),
        ]
    rows = []
    withheld = 0
    for entry in payment:
        label = entry.layout.label or ""
        if entry.earning_period is not None:
            label += f", ajalle {format_period(entry.earning_period, 'fi')}"
        rows.append((label, entry.gross.cents))
        withheld += entry.layout.withholding.cents if entry.layout.withholding else 0
    return [*rows, (_WITHHOLDING, withheld)]


def _payer_table(entries: list[_Entry], payer: PayerLayout, restyled: bool) -> Table:
    """Month heading, each payment's rows under its date, then the month total."""
    head = ParagraphStyle("register-head", parent=SMALL, fontName="Helvetica-Bold")
    if restyled:
        head = ParagraphStyle("register-blue-head", parent=head, textColor=_BLUE)
    head_right = ParagraphStyle("register-head-right", parent=head, alignment=TA_RIGHT)
    right = ParagraphStyle("register-right", parent=SMALL, alignment=TA_RIGHT)

    def block(first: str, rows: list[_Row]) -> list[list[Flowable | str]]:
        return [
            [text(first, SMALL) if i == 0 else "", text(label, SMALL), text(_amount(cents), right)]
            for i, (label, cents) in enumerate(rows)
        ]

    data: list[list[Flowable | str]] = [
        [text("Maksupäivä", head), text("Tulon tai maksun tyyppi", head), text("Summa", head_right)]
    ]
    month_rows = []
    for (year, month), in_month in groupby(
        entries, key=lambda e: (e.payment_date.year, e.payment_date.month)
    ):
        month_rows.append(len(data))
        data.append([text(f"{_MONTHS[month - 1]} {year}", head), "", ""])
        totals: dict[str, int] = {}
        for day, payment in groupby(in_month, key=lambda e: e.payment_date):
            rows = _payment_rows(list(payment), payer)
            data += block(format_date(day, "fi"), rows)
            for label, cents in rows:
                totals[label] = totals.get(label, 0) + cents
        # The tax withheld closes the total, also when a later payment brings a new label.
        totals[_WITHHOLDING] = totals.pop(_WITHHOLDING)
        data += block(_MONTH_TOTAL, list(totals.items()))

    style = TableStyle(
        [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]
    )
    for row in month_rows:
        style.add("SPAN", (0, row), (-1, row))
        style.add("TOPPADDING", (0, row), (-1, row), 5)
    if restyled:
        style.add("ROWBACKGROUNDS", (0, 1), (-1, -1), [None, _STRIPE])
        style.add("BACKGROUND", (0, 0), (-1, 0), _SHADE)
        style.add("LINEBELOW", (0, 0), (-1, 0), 0.8, _SHADE)
        style.add("TOPPADDING", (0, 0), (-1, 0), 5)
        style.add("BOTTOMPADDING", (0, 0), (-1, 0), 5)
        for row in month_rows:
            style.add("BACKGROUND", (0, row), (-1, row), _STRIPE)
    table = Table(data, colWidths=[28 * mm, 112 * mm, 30 * mm], hAlign="LEFT", repeatRows=1)
    table.setStyle(style)
    return table


def _amount(cents: int) -> str:
    return format_amount(Money(cents=cents))
