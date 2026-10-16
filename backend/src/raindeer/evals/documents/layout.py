"""Building blocks shared by the renderers: page template with the TEST mark, styles, tables.

Only reportlab's standard fonts are used (Helvetica, WinAnsi: covers ä, ö, å and €), so no font
file is embedded. `invariant` drops reportlab's timestamps and random document id, and the
page streams stay uncompressed, so the bytes don't depend on the platform's zlib build.
"""

import copy
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from raindeer.evals.documents.formatting import EN_DASH, Language
from raindeer.evals.documents.sources import Party

# Every page carries it, in the header and the footer (task 3.3).
TEST_MARK = "TEST"
_HEADER = {
    "fi": f"TEST {EN_DASH} SYNTEETTINEN TESTIASIAKIRJA, EI OIKEA ASIAKIRJA",
    "sv": f"TEST {EN_DASH} SYNTETISKT TESTDOKUMENT, INTE ETT VERKLIGT DOKUMENT",
}
# Tests look for the footer on every page.
FOOTER = {"fi": "TEST · sivu {page}", "sv": "TEST · sida {page}"}
# An unsigned draft attached to an offer (task 3.3b): title suffix and the note under it.
DRAFT_TITLE = f" {EN_DASH} LUONNOS"
DRAFT_NOTE = f"LUONNOS {EN_DASH} EI ALLEKIRJOITETTU."
_MARK_COLOR = colors.HexColor("#B00020")
_RULE_COLOR = colors.HexColor("#999999")

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=12.5, spaceAfter=4)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10)
BOLD = ParagraphStyle("bold", parent=BODY, fontName="Helvetica-Bold")
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)
BOLD_RIGHT = ParagraphStyle("bold-right", parent=BOLD, alignment=TA_RIGHT)
TITLE = ParagraphStyle(
    "title", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=17, spaceAfter=8
)
HEADING = ParagraphStyle(
    "heading",
    parent=BODY,
    fontName="Helvetica-Bold",
    fontSize=10.5,
    leading=13,
    spaceBefore=8,
    spaceAfter=4,
)
LOGO = ParagraphStyle("logo", parent=BODY, fontName="Helvetica-Bold", fontSize=18, leading=21)


@dataclass(frozen=True)
class PageSetup:
    size: tuple[float, float] = A4
    margin: float = 20 * mm
    mark_size: float = 7.5

    @property
    def frame_width(self) -> float:
        return self.size[0] - 2 * self.margin


A4_PAGE = PageSetup()
# A till receipt: narrow and long, small margins.
RECEIPT_PAGE = PageSetup(size=(80 * mm, 190 * mm), margin=6 * mm, mark_size=5.5)


PageDecorator = Callable[[Canvas, PageSetup, int, int], None]


@dataclass
class Document:
    """What a renderer returns: flowables on a page setup."""

    flowables: list[Flowable]
    page: PageSetup = A4_PAGE
    language: Language = "fi"
    title: str = ""
    # A line under the TEST header from the second page on (the register's "Aikaväli" head).
    running_head: str | None = None
    # Draws behind each page's content, after the TEST mark: (canvas, page, number, page count).
    # A decorated document is laid out twice, the first time to count its pages (task 3.3d).
    decorate: PageDecorator | None = None


def build_pdf(document: Document) -> bytes:
    """Lay out the flowables; header and footer carry the TEST mark on every page."""
    if document.decorate is None:
        return _build(document, document.flowables, 0)[0]
    _, count = _build(document, copy.deepcopy(document.flowables), 0)
    return _build(document, document.flowables, count)[0]


def _build(document: Document, flowables: list[Flowable], page_count: int) -> tuple[bytes, int]:
    """The PDF and its page count. `page_count` is what the decorator is told."""
    page = document.page
    pages = [0]
    header = _HEADER[document.language]
    footer = FOOTER[document.language]

    def mark(canvas: Canvas, _doc: SimpleDocTemplate) -> None:
        width, height = page.size
        canvas.saveState()
        canvas.setFillColor(_MARK_COLOR)
        canvas.setFont("Helvetica-Bold", page.mark_size)
        canvas.drawString(page.margin, height - page.margin / 2, header)
        canvas.drawRightString(
            width - page.margin, page.margin / 2, footer.format(page=canvas.getPageNumber())
        )
        if document.running_head is not None and canvas.getPageNumber() > 1:
            canvas.setFillColor(colors.black)
            canvas.setFont("Helvetica", 8)
            canvas.drawString(page.margin, height - page.margin * 0.8, document.running_head)
        canvas.restoreState()
        pages[0] = canvas.getPageNumber()
        if document.decorate is not None:
            canvas.saveState()
            document.decorate(canvas, page, canvas.getPageNumber(), page_count)
            canvas.restoreState()

    buffer = BytesIO()
    template = SimpleDocTemplate(
        buffer,
        pagesize=page.size,
        leftMargin=page.margin,
        rightMargin=page.margin,
        topMargin=page.margin,
        bottomMargin=page.margin,
        title=f"{TEST_MARK} {document.title}",
        author="rAIndeer synthetic test data",
        invariant=1,
        pageCompression=0,
    )
    template.build(flowables, onFirstPage=mark, onLaterPages=mark)
    return buffer.getvalue(), pages[0]


def text(value: str, style: ParagraphStyle = BODY) -> Paragraph:
    """A paragraph of plain text (escaped, so `&` and `<` print as themselves)."""
    return Paragraph(escape(value), style)


def lines(values: Sequence[str], style: ParagraphStyle = BODY) -> Paragraph:
    """Lines of plain text in one paragraph."""
    return Paragraph("<br/>".join(escape(v) for v in values), style)


def bold_label(label: str, value: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(f"<b>{escape(label)}</b> {escape(value)}", style)


def space(height_mm: float) -> Spacer:
    return Spacer(1, height_mm * mm)


def address_lines(party: Party) -> list[str]:
    return [v for v in (party.name, party.street, party.postal_city) if v]


def contact_lines(party: Party, labels: dict[str, str]) -> list[str]:
    """Phone, email and IBAN, for the ones the party has and `labels` names."""
    found = []
    for key, value in (("phone", party.phone), ("email", party.email), ("iban", party.iban)):
        if value and key in labels:
            found.append(f"{labels[key]} {value}")
    return found


def columns(left: list[Flowable], right: list[Flowable], widths: tuple[float, float]) -> Table:
    """Two side-by-side columns, e.g. the address block and the reference box of a letter."""
    table = Table([[left, right]], colWidths=list(widths))
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def key_values(rows: Sequence[tuple[str, str]], widths: tuple[float, float]) -> Table:
    """Label and value rows without grid lines."""
    data = [[text(label, BOLD), text(value)] for label, value in rows]
    table = Table(data, colWidths=list(widths), hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    return table


def grid(
    header: Sequence[str],
    rows: Sequence[Sequence[str | Flowable]],
    widths: Sequence[float],
    right_aligned: Sequence[int] = (),
    style: ParagraphStyle = BODY,
) -> Table:
    """A ruled table with a header row; columns in `right_aligned` hold amounts."""
    right = ParagraphStyle(f"{style.name}-right", parent=style, alignment=TA_RIGHT)

    def cell(value: str | Flowable, column: int) -> Flowable:
        if isinstance(value, str):
            return text(value, right if column in right_aligned else style)
        return value

    head_style = ParagraphStyle(f"{style.name}-head", parent=style, fontName="Helvetica-Bold")
    head_right = ParagraphStyle(f"{style.name}-head-right", parent=head_style, alignment=TA_RIGHT)
    data: list[list[Flowable]] = [
        [text(h, head_right if i in right_aligned else head_style) for i, h in enumerate(header)]
    ]
    data += [[cell(value, i) for i, value in enumerate(row)] for row in rows]
    table = Table(data, colWidths=list(widths), hAlign="LEFT", repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
                ("LINEBELOW", (0, 1), (-1, -1), 0.3, _RULE_COLOR),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table
