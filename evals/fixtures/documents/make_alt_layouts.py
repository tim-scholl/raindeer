# /// script
# requires-python = ">=3.12"
# dependencies = ["reportlab>=4"]
# ///
"""Render the student demo documents (TEST) again in other layouts, into <case>/alt-layout/ and its en/.

Offices change their templates over time; these copies check that reading a document doesn't depend on
one layout. The content comes from each case's own make_student_documents.py: this script runs its
document functions with the layout helpers (para, table, key_values, letter_head, section, ...) swapped
for ones that record what would be drawn, then lays each document out again in another template per
sender. Every text, amount and date is the case script's, so content edits there carry over on the
next run. Run from this directory:

    uv run make_alt_layouts.py

Output is byte-reproducible (ReportLab invariant mode). What changes per template: student-demo/README.md,
"Alternative layout".
"""

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Flowable,
    Frame,
    FrameBreak,
    HRFlowable,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

HERE = Path(__file__).parent
CASES = ["student-demo", "student-demo-2"]

MARGIN = 18 * mm
TOP = 24 * mm  # leaves room under the TEST band for the page number
BOTTOM = 18 * mm
BODY = A4[0] - 2 * MARGIN
WIDE = landscape(A4)[0] - 2 * MARGIN
GUTTER = 8 * mm
BOX_PADDING = 9
NO_PADDING = {"leftPadding": 0, "rightPadding": 0, "topPadding": 0, "bottomPadding": 0}

GREY = colors.HexColor("#5A5A5A")
RULE = colors.HexColor("#9A9A9A")
SHADE = colors.HexColor("#EDEDED")


# --- what the case scripts' layout helpers record -------------------------------------------------
@dataclass
class Para:
    text: str
    style: str  # the case script's style name: h1, h2, p, small or right


@dataclass
class Grid:
    rows: list
    widths: list
    header: bool
    total_rows: tuple
    right_cols: tuple


@dataclass
class Fields:
    pairs: list


@dataclass
class Head:
    sender: list
    kind: str
    date: str
    recipient: list
    extra: list


@dataclass
class Section:
    number: int
    title: str
    texts: tuple


@dataclass
class Signatures:
    left_name: str
    left_role: str
    right_name: str
    right_role: str


@dataclass
class Gap:
    height: float


class Break:
    pass


@dataclass
class Group:
    items: list


def record(docs):
    """Swaps a case script's layout helpers for ones that return the elements above."""
    docs.para = lambda text, style=docs.P: Para(text, style.name)
    docs.table = lambda rows, widths, *, header=True, total_rows=(), align_right_cols=(), style=None: Grid(
        rows, widths, header, tuple(total_rows), tuple(align_right_cols))
    docs.key_values = lambda pairs, label_width=None: Fields(pairs)
    docs.letter_head = lambda sender, kind, date, recipient, extra_right=(): [
        Head(sender, kind, date, recipient, list(extra_right))]
    docs.section = lambda number, title, *texts: Section(number, title, texts)
    docs.signature_lines = Signatures
    docs.Spacer = lambda _width, height: Gap(height)
    docs.PageBreak = Break
    docs.KeepTogether = Group
    docs.build = lambda filename, title, footer_id, story: write(docs, filename, title, footer_id, story)
    docs.incomes_register_report = lambda *args, **kwargs: register_report(docs, *args, **kwargs)


def _parts(story):
    """The story split at its page breaks."""
    parts = [[]]
    for item in story:
        if isinstance(item, Break):
            parts.append([])
        else:
            parts[-1].append(item)
    return parts


def _clauses(items):
    """A contract's opening paragraphs, its numbered sections and its signatures."""
    first = next(i for i, item in enumerate(items) if isinstance(item, Section))
    *sections, gap, signatures = items[first:]
    assert all(isinstance(s, Section) for s in sections) and isinstance(gap, Gap)
    assert isinstance(signatures, Signatures)
    return items[:first], sections, signatures


# --- house styles -------------------------------------------------------------------------------------
def _table(rows, widths, style=(), **kwargs):
    table = Table(rows, colWidths=widths, **kwargs)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), *style]))
    return table


class Look:
    """One sender's template: fonts, sizes and colours, and how it draws text, tables and fields."""

    def __init__(self, name, font, bold, *, size=9.5, accent=colors.black, tint=SHADE,
                 justify=False, filled_header=True):
        self.bold, self.accent, self.tint, self.filled_header = bold, accent, tint, filled_header
        body = ParagraphStyle(f"{name}_p", fontName=font, fontSize=size, leading=size * 1.36, spaceAfter=4,
                              alignment=TA_JUSTIFY if justify else TA_LEFT)
        cell = ParagraphStyle(f"{name}_cell", body, fontSize=size - 1, leading=(size - 1) * 1.25, spaceAfter=0,
                              alignment=TA_LEFT)
        self.styles = {
            "p": body,
            "right": ParagraphStyle(f"{name}_right", body, alignment=TA_RIGHT),
            "small": ParagraphStyle(f"{name}_small", body, fontSize=size - 1.5, leading=(size - 1.5) * 1.3,
                                    textColor=GREY),
            "h1": ParagraphStyle(f"{name}_h1", body, fontName=bold, fontSize=size + 6, leading=(size + 6) * 1.2,
                                 textColor=accent, spaceAfter=6, alignment=TA_LEFT),
            "h2": ParagraphStyle(f"{name}_h2", body, fontName=bold, fontSize=size + 1.5, leading=(size + 1.5) * 1.25,
                                 textColor=accent, spaceBefore=9, spaceAfter=3, alignment=TA_LEFT, keepWithNext=1),
            "cell": cell,
            "cell_small": ParagraphStyle(f"{name}_cell_small", cell, fontSize=size - 2, leading=(size - 2) * 1.25),
            "label": ParagraphStyle(f"{name}_label", cell, fontSize=size - 2, leading=(size - 2) * 1.25,
                                    textColor=GREY),
            "figure": ParagraphStyle(f"{name}_figure", cell, fontName=bold, fontSize=size + 3.5,
                                     leading=(size + 3.5) * 1.25),
            "bullet": ParagraphStyle(f"{name}_bullet", body, leftIndent=5 * mm, bulletIndent=1 * mm, spaceAfter=2),
        }
        self._derived = {}

    def style(self, base, *, align=None, bold=False, color=None):
        """`base` with another alignment, the bold font or another colour."""
        key = (base, align, bold, color.hexval() if color else None)
        if key not in self._derived:
            parent = self.styles[base]
            self._derived[key] = ParagraphStyle(
                f"{parent.name}_{len(self._derived)}", parent,
                alignment=parent.alignment if align is None else align,
                fontName=self.bold if bold else parent.fontName, textColor=color or parent.textColor)
        return self._derived[key]

    def cell(self, value, *, base="cell", align=None, bold=False, color=None):
        """A table cell: a recorded paragraph keeps its markup, plain text is escaped."""
        if isinstance(value, Para):
            return Paragraph(value.text, self.style("cell_small" if value.style == "small" else base, align=align,
                                                    bold=bold, color=color))
        return Paragraph(escape(str(value)), self.style(base, align=align, bold=bold, color=color))

    def flow(self, items, width, *, boxed_groups=False):
        """Recorded elements in this template; flowables a layout made already pass through."""
        out = []
        for item in items:
            match item:
                case Flowable():
                    out.append(item)
                case Para(text, style):
                    out.append(Paragraph(text, self.styles[style]))
                case Gap(height):
                    out.append(Spacer(1, height))
                case Group(inner) if boxed_groups:
                    out.append(self.box(self.flow(inner, width - 2 * BOX_PADDING), width))
                case Group(inner):
                    out.append(KeepTogether(self.flow(inner, width)))
                case Grid():
                    out.append(self.grid(item, width))
                case Fields(pairs):
                    out.append(self.boxes(pairs, width))
                case _:
                    raise TypeError(f"{type(item).__name__} needs the layout's own handling")
        return out

    def grid(self, grid, width, *, order=None, zebra=False):
        """A recorded table with its columns in `order` and its widths scaled to `width`."""
        order = list(range(len(grid.widths))) if order is None else order
        bold_rows = ({0} if grid.header else set()) | set(grid.total_rows)
        inverted = grid.header and self.filled_header
        rows = [[self.cell(row[c], align=TA_RIGHT if c in grid.right_cols else None, bold=r in bold_rows,
                           color=colors.white if inverted and r == 0 else None) for c in order]
                for r, row in enumerate(grid.rows)]
        style = [("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if inverted:
            style.append(("BACKGROUND", (0, 0), (-1, 0), self.accent))
        elif grid.header:
            style.append(("LINEBELOW", (0, 0), (-1, 0), 1, colors.black))
        for r in grid.total_rows:
            style.append(("LINEABOVE", (0, r), (-1, r), 0.8, colors.black))
        if zebra:
            style += [("BACKGROUND", (0, r), (-1, r), self.tint) for r in range(2 if grid.header else 1, len(rows), 2)
                      if r not in grid.total_rows]
        scale = width / sum(grid.widths)
        return _table(rows, [grid.widths[c] * scale for c in order], style, repeatRows=1 if grid.header else 0,
                      hAlign="LEFT")

    def across(self, pairs, width, *, value="cell"):
        """Label/value pairs as columns, each label above its value."""
        rows = [[self.cell(label, base="label") for label, _ in pairs], [self.cell(v, base=value) for _, v in pairs]]
        return _table(rows, [width / len(pairs)] * len(pairs),
                      [("BOX", (0, 0), (-1, -1), 0.5, RULE), ("LINEBEFORE", (1, 0), (-1, -1), 0.25, RULE),
                       ("TOPPADDING", (0, 0), (-1, 0), 4), ("BOTTOMPADDING", (0, -1), (-1, -1), 5)])

    def boxes(self, pairs, width, columns=3):
        """Label/value pairs in a grid of boxes, `columns` to a row."""
        cells = [[self.cell(label, base="label"), self.cell(value)] for label, value in pairs]
        cells += [""] * (-len(cells) % columns)
        return _table([cells[i:i + columns] for i in range(0, len(cells), columns)], [width / columns] * columns,
                      [("BOX", (0, 0), (-1, -1), 0.6, colors.black), ("INNERGRID", (0, 0), (-1, -1), 0.25, RULE),
                       ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)])

    def bullets(self, pairs):
        return [Paragraph(f"<b>{label}:</b> {value}", self.styles["bullet"], bulletText="•")
                for label, value in pairs]

    def box(self, flowables, width):
        """A shaded block with a bar on its left edge."""
        return _table([[flowables]], [width],
                      [("BACKGROUND", (0, 0), (-1, -1), self.tint), ("LINEBEFORE", (0, 0), (0, -1), 2.5, self.accent),
                       ("LEFTPADDING", (0, 0), (-1, -1), BOX_PADDING), ("RIGHTPADDING", (0, 0), (-1, -1), BOX_PADDING),
                       ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)])

    def clauses(self, sections, width, title_width=46 * mm):
        """Numbered sections as a form: the title in a shaded column, the text beside it."""
        rows = [[self.cell(f"{s.number}. {s.title}", bold=True),
                 [Paragraph(text, self.styles["cell"]) for text in s.texts]] for s in sections]
        return _table(rows, [title_width, width - title_width],
                      [("GRID", (0, 0), (-1, -1), 0.4, RULE), ("BACKGROUND", (0, 0), (0, -1), self.tint),
                       ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)])

    def signature_boxes(self, signatures, width):
        """The parties side by side: role at the top of a box, room to sign, name under a line."""
        side = (width - GUTTER) / 2
        rows = [[self.cell(signatures.left_role, base="label"), "", self.cell(signatures.right_role, base="label")],
                ["", "", ""],
                [Paragraph(f"<i>{signatures.left_name}</i>", self.styles["cell"]), "",
                 Paragraph(f"<i>{signatures.right_name}</i>", self.styles["cell"])]]
        return _table(rows, [side, GUTTER, side],
                      [("BOX", (0, 0), (0, -1), 0.5, RULE), ("BOX", (2, 0), (2, -1), 0.5, RULE),
                       ("LINEABOVE", (0, 2), (0, 2), 0.8, colors.black),
                       ("LINEABOVE", (2, 2), (2, 2), 0.8, colors.black)],
                      rowHeights=[None, 14 * mm, None])

    def signature_stack(self, signatures, width):
        """The parties one below the other: name over a line, role under it."""
        rows, style = [], []
        for name, role in [(signatures.left_name, signatures.left_role),
                           (signatures.right_name, signatures.right_role)]:
            r = len(rows)
            rows += [[Paragraph(f"<i>{name}</i>", self.styles["cell"])], [self.cell(role, base="label")]]
            style += [("LINEBELOW", (0, r), (0, r), 0.8, colors.black), ("TOPPADDING", (0, r), (0, r), 12 * mm),
                      ("BOTTOMPADDING", (0, r + 1), (0, r + 1), 4 * mm)]
        return _table(rows, [width], style, hAlign="LEFT")


KELA = Look("kela", "Helvetica", "Helvetica-Bold", accent=colors.HexColor("#2B5D7C"),
            tint=colors.HexColor("#EAF1F5"))
VERO = Look("vero", "Helvetica", "Helvetica-Bold", accent=colors.HexColor("#5B2C6F"),
            tint=colors.HexColor("#F2ECF5"))
EMPLOYER = Look("employer", "Helvetica", "Helvetica-Bold", accent=colors.HexColor("#1F5F5B"),
                tint=colors.HexColor("#E6F0EF"))
PAYROLL = Look("payroll", "Courier", "Courier-Bold", size=8.5, filled_header=False)
LANDLORD = Look("landlord", "Times-Roman", "Times-Bold", size=9.5, accent=colors.HexColor("#6B2E1A"),
                tint=colors.HexColor("#F4ECE6"), justify=True)
REGISTER = Look("register", "Helvetica", "Helvetica-Bold", size=9, accent=colors.HexColor("#24506B"),
                tint=colors.HexColor("#ECF1F4"))


# --- one layout per sender ----------------------------------------------------------------------------
def _body(pagesize=A4):
    width, height = pagesize
    return Frame(MARGIN, BOTTOM, width - 2 * MARGIN, height - TOP - BOTTOM, id="body", **NO_PADDING)


def _single(pagesize=A4):
    """Page templates as (name, frames, next template): here one full-width frame on every page."""
    return [("page", [_body(pagesize)], None)]


def decision_layout(story):
    """Kela: the decision's details in a shaded sidebar beside the address; info blocks boxed;
    the benefits table with the amount before the period."""
    look = KELA
    head, title, details, *body = story
    top = _table([[Paragraph("<br/>".join(head.sender), look.styles["p"]),
                   Paragraph(head.kind, look.style("h1", align=TA_RIGHT))]], [BODY * 0.6, BODY * 0.4],
                 [("LINEBELOW", (0, 0), (-1, 0), 1.5, look.accent), ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                  ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    sidebar = [Paragraph(f"<b>{head.date}</b>", look.styles["cell"]), *(look.cell(x) for x in head.extra)]
    for label, value in details.pairs:
        sidebar += [Spacer(1, 2 * mm), look.cell(label, base="label"), look.cell(value)]
    address = _table([[Paragraph("<br/>".join(head.recipient), look.styles["p"]), sidebar]], [BODY * 0.52, BODY * 0.48],
                     [("BACKGROUND", (1, 0), (1, 0), look.tint), ("LEFTPADDING", (0, 0), (0, 0), 0),
                      ("TOPPADDING", (0, 0), (0, 0), 12 * mm), ("LEFTPADDING", (1, 0), (1, 0), 4 * mm),
                      ("TOPPADDING", (1, 0), (1, 0), 3 * mm), ("BOTTOMPADDING", (1, 0), (1, 0), 3 * mm)])
    body = [look.grid(x, BODY, order=[0, 2, 1]) if isinstance(x, Grid) else x for x in body]
    flowables = [top, Spacer(1, 6 * mm), address, Spacer(1, 7 * mm), Paragraph(title.text, look.styles["h1"]),
                 *look.flow(body, BODY, boxed_groups=True)]
    return flowables, A4, _single()


def tax_card_layout(story):
    """Vero: page 1 is the payer's part, in a dashed slip under the address; page 2 the taxpayer's.
    The rates read across, each label above its figure."""
    look = VERO
    own, payer = _parts(story)
    head, *own = own

    def card(items, width):
        out = []
        for item in items:
            if isinstance(item, Fields):
                item = look.across(item.pairs, width)
            elif isinstance(item, Grid) and not item.header:
                item = look.across(item.rows, width, value="figure")
            out.append(item)
        return look.flow(out, width)

    top = _table([[[Paragraph(head.kind, look.styles["h1"]),
                    Paragraph("<br/>".join([*head.extra, head.date]), look.styles["p"])],
                   Paragraph("<br/>".join(head.sender), look.style("p", align=TA_RIGHT))]],
                 [BODY * 0.55, BODY * 0.45],
                 [("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    pad = 7 * mm
    slip = _table([[card(payer, BODY - 2 * pad)]], [BODY],
                  [("BOX", (0, 0), (-1, -1), 0.8, look.accent, None, (4, 3)), ("LEFTPADDING", (0, 0), (-1, -1), pad),
                   ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), 4 * mm),
                   ("BOTTOMPADDING", (0, 0), (-1, -1), 5 * mm)])
    flowables = [top, Spacer(1, 8 * mm), Paragraph("<br/>".join(head.recipient), look.styles["p"]),
                 Spacer(1, 14 * mm), slip, PageBreak(), *card(own, BODY)]
    return flowables, A4, _single()


def payslip_layout(story):
    """Payroll printout: landscape, monospaced; earnings and deductions side by side, the deductions'
    rate before its basis; the year to date across."""
    look = PAYROLL
    head, details, earnings_title, earnings, deductions_title, deductions, _, net, ytd_title, ytd, _, note = story
    [(net_label, net_amount)] = net.rows
    top = _table([[Paragraph("<br/>".join(head.sender), look.styles["p"]),
                   Paragraph("<br/>".join(head.recipient), look.styles["p"]),
                   [Paragraph(head.kind, look.style("h1", align=TA_RIGHT)),
                    Paragraph(head.date, look.style("p", align=TA_RIGHT))]]], [WIDE * 0.36, WIDE * 0.32, WIDE * 0.32],
                 [("LINEBELOW", (0, 0), (-1, 0), 1.5, colors.black), ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                  ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    half = (WIDE - GUTTER) / 2
    pay = _table([[[Paragraph(earnings_title.text, look.styles["h2"]), look.grid(earnings, half)], "",
                   [Paragraph(deductions_title.text, look.styles["h2"]),
                    look.grid(deductions, half, order=[0, 2, 1, 3])]]],
                 [half, GUTTER, half], [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])
    net_box = _table([[look.cell(net_label, bold=True), look.cell(net_amount, align=TA_RIGHT, bold=True)]],
                     [90 * mm, 40 * mm], [("BOX", (0, 0), (-1, -1), 1.2, colors.black),
                                          ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)],
                     hAlign="RIGHT")
    columns = len(ytd.rows)
    first = 45 * mm
    ytd_across = Grid([list(r) for r in zip(*ytd.rows, strict=True)],
                      [first] + [(WIDE - first) / (columns - 1)] * (columns - 1),
                      header=True, total_rows=(), right_cols=tuple(range(1, columns)))
    flowables = [top, Spacer(1, 5 * mm), look.boxes(details.pairs, WIDE), Spacer(1, 2 * mm), pay, Spacer(1, 5 * mm),
                 net_box, Paragraph(ytd_title.text, look.styles["h2"]), look.grid(ytd_across, WIDE), Spacer(1, 5 * mm),
                 Paragraph(note.text, look.styles["small"])]
    return flowables, landscape(A4), _single(landscape(A4))


def _offer_letter(look, items):
    """The employer's letter: sender and kind in a coloured band, the address on the right, the terms
    as a bulleted list."""
    head, title, *body = items
    white = look.style("p", color=colors.white)
    band = _table([[Paragraph("<br/>".join(head.sender), white),
                    [Paragraph(head.kind, look.style("h2", align=TA_RIGHT, color=colors.white)),
                     Paragraph(head.date, look.style("p", align=TA_RIGHT, color=colors.white))]]],
                  [BODY * 0.6, BODY * 0.4],
                  [("BACKGROUND", (0, 0), (-1, -1), look.accent), ("LEFTPADDING", (0, 0), (-1, -1), 6 * mm),
                   ("RIGHTPADDING", (0, 0), (-1, -1), 6 * mm), ("TOPPADDING", (0, 0), (-1, -1), 4 * mm),
                   ("BOTTOMPADDING", (0, 0), (-1, -1), 4 * mm)])
    address = _table([["", Paragraph("<br/>".join(head.recipient), look.styles["p"])]], [BODY * 0.55, BODY * 0.45])
    letter = []
    for item in body:
        letter += look.bullets(item.pairs) if isinstance(item, Fields) else [item]
    return [band, Spacer(1, 10 * mm), address, Spacer(1, 10 * mm), Paragraph(title.text, look.styles["h1"]),
            *look.flow(letter, BODY)]


def contract_layout(story):
    """Employment contract as a form: each section a row with its title in a shaded column; signature
    boxes. A job offer's letter comes first in the employer's letter template."""
    look = EMPLOYER
    *cover, contract = _parts(story)
    (title, reference), sections, signatures = _clauses(contract)
    flowables = (_offer_letter(look, cover[0]) + [PageBreak()]) if cover else []
    flowables += [
        _table([[Paragraph(title.text, look.styles["h1"]),
                 Paragraph(reference.text, look.style("small", align=TA_RIGHT))]],
               [BODY * 0.55, BODY * 0.45],
               [("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, look.accent),
                ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)]),
        Spacer(1, 5 * mm), look.clauses(sections, BODY), Spacer(1, 12 * mm), look.signature_boxes(signatures, BODY),
    ]
    return flowables, A4, _single()


def _lease_templates(cover):
    """The title across the top of the lease's first page, then two columns."""
    width, height = A4
    column = (BODY - GUTTER) / 2
    title_height = 34 * mm
    top = height - TOP

    def columns(frame_top, name):
        return [Frame(MARGIN + i * (column + GUTTER), BOTTOM, column, frame_top - BOTTOM, id=f"{name}{i}", **NO_PADDING)
                for i in range(2)]

    title = Frame(MARGIN, top - title_height, BODY, title_height, id="title", **NO_PADDING)
    templates = [("first", [title, *columns(top - title_height - 3 * mm, "first")], "next"),
                 ("next", columns(top, "next"), None)]
    return [("cover", [_body()], None), *templates] if cover else templates


def _rental_offer(look, items):
    """The landlord's letter: sender left and date right above a rule."""
    sender, _, title, body, date = items
    top = _table([[Paragraph(sender.text, look.styles["p"]),
                   Paragraph(date.text, look.style("small", align=TA_RIGHT))]],
                 [BODY * 0.6, BODY * 0.4],
                 [("LINEBELOW", (0, 0), (-1, 0), 0.8, look.accent), ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
                  ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    return [top, Spacer(1, 14 * mm), Paragraph(title.text, look.styles["h1"]), Paragraph(body.text, look.styles["p"])]


def lease_layout(story):
    """Lease in a serif, justified, two-column form under a centred title; the parties sign one below
    the other. A rental offer's letter comes first."""
    look = LANDLORD
    *cover, lease = _parts(story)
    (title, *notes), sections, signatures = _clauses(lease)
    flowables = (_rental_offer(look, cover[0]) + [NextPageTemplate("first"), PageBreak()]) if cover else []
    flowables += [Paragraph(title.text, look.style("h1", align=TA_CENTER)),
                  *(Paragraph(note.text, look.style(note.style, align=TA_CENTER)) for note in notes),
                  HRFlowable(width="100%", thickness=0.8, color=look.accent, spaceBefore=2 * mm), FrameBreak()]
    for section in sections:
        first, *rest = section.texts
        flowables += [KeepTogether([Paragraph(f"{section.number}. {section.title}", look.styles["h2"]),
                                    Paragraph(first, look.styles["p"])]),
                      *(Paragraph(text, look.styles["p"]) for text in rest)]
    flowables += [Spacer(1, 4 * mm), look.signature_stack(signatures, (BODY - GUTTER) / 2)]
    return flowables, A4, _lease_templates(bool(cover))


def extract_layout(story):
    """Incomes Register extract: landscape; search criteria across; the note first; striped tables with
    the payer first, the payment date after the period and the tax before the amount."""
    look = REGISTER
    issuer, title, criteria, wages_title, wages, benefits_title, benefits, _, note = story
    order = [1, 2, 3, 0, 5, 4]
    top = _table([[Paragraph(title.text, look.styles["h1"]), Paragraph(issuer.text, look.style("p", align=TA_RIGHT))]],
                 [WIDE * 0.7, WIDE * 0.3],
                 [("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, look.accent),
                  ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    flowables = [top, Spacer(1, 4 * mm), look.across(criteria.pairs, WIDE), Spacer(1, 3 * mm),
                 look.box([Paragraph(note.text, look.styles["small"])], WIDE),
                 Paragraph(wages_title.text, look.styles["h2"]), look.grid(wages, WIDE, order=order, zebra=True),
                 Paragraph(benefits_title.text, look.styles["h2"]), look.grid(benefits, WIDE, order=order, zebra=True)]
    return flowables, landscape(A4), _single(landscape(A4))


# Keyed by the start of the documents' footer IDs. The Incomes Register report doesn't go through build().
LAYOUTS = {"TEST-OT": decision_layout, "TEST-VK": tax_card_layout, "TEST-PL": payslip_layout,
           "TEST-TS": contract_layout, "TEST-VS": lease_layout, "TEST-TR": extract_layout}


def register_report(docs, filename_fi, filename_en, footer_id, *, created_date, created_time, period, payers,
                    benefits=()):
    """Incomes Register report without a cover page: the cover's details in a box on page 1, and per
    payment the amount and the month total side by side instead of one below the other.

    Takes the case script's incomes_register_report arguments. That function writes the report's own
    labels inline, so they are repeated here."""
    t, look = docs.t, REGISTER
    accent_bold = look.style("cell", bold=True, color=look.accent)
    wordmark = ParagraphStyle("register_wordmark", look.styles["h1"], fontSize=22, leading=26, spaceAfter=2)
    fields = t([("Tulonsaaja:", docs.STUDENT), ("Tunniste", docs.HETU), ("Maakoodi:", "FI Suomi"),
                ("Tunnisteen tyyppi:", "Henkilötunnus (suomalainen)"), ("Aikaväli:", period.replace("-", "–"))],
               [("Income earner:", docs.STUDENT), ("Identifier", docs.HETU), ("Country code:", "FI Finland"),
                ("Identifier type:", "Personal identity code (Finnish)"), ("Period:", period.replace("-", "–"))])

    def payments_table(payments):
        rows = [[Paragraph(t("Tulon tai maksun tyyppi", "Type of income or payment"), accent_bold),
                 Paragraph(t("Summa", "Amount"), look.style("cell", align=TA_CENTER, bold=True, color=look.accent)),
                 ""],
                ["", Paragraph(t("Maksupäivä", "Payment date"), look.style("cell", align=TA_RIGHT, bold=True)),
                 Paragraph(t("Kuukausi yhteensä", "Month total"), look.style("cell", align=TA_RIGHT, bold=True))]]
        style = [("SPAN", (1, 0), (2, 0)), ("BACKGROUND", (0, 0), (-1, 1), look.tint),
                 ("LINEBELOW", (0, 1), (-1, 1), 0.8, look.accent), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]
        for payday, items in payments:  # one payment a month in these cases, as in the case scripts
            r = len(rows)
            rows.append([Paragraph(docs._month_name(payday), accent_bold),
                         Paragraph(payday, look.style("cell", align=TA_RIGHT, bold=True)), ""])
            style += [("LINEABOVE", (0, r), (-1, r), 0.4, RULE), ("TOPPADDING", (0, r), (-1, r), 6)]
            rows += [[look.cell(label), look.cell(docs.eur(amount), align=TA_RIGHT),
                      look.cell(docs.eur(amount), align=TA_RIGHT)] for label, amount in items]
        return _table(rows, [BODY - 70 * mm, 35 * mm, 35 * mm], style, repeatRows=2, hAlign="LEFT")

    def payer_block(payer, payments, title=None):
        """The payer's heading, after the section's if given, starts a page unless a month's rows fit under it."""
        heading = [Paragraph(title, look.styles["h1"])] if title else []
        return [CondPageBreak(45 * mm), *heading, Paragraph(f"{t('Maksaja', 'Payer')}: {payer}", look.styles["h2"]),
                Spacer(1, 2 * mm), payments_table(payments)]

    top = _table([[[Paragraph(t("TULOREKISTERI", "INCOMES REGISTER"), wordmark),
                    Paragraph(t("Raportti tulonsaajalle", "Report for the income earner"), look.styles["h2"])],
                   Paragraph(f"{created_date}<br/>{t(f'klo {created_time}', f'at {created_time}')}",
                             look.style("p", align=TA_RIGHT))]], [BODY * 0.65, BODY * 0.35],
                 [("LINEBELOW", (0, 0), (-1, 0), 1.5, look.accent), ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                  ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)])
    details = _table([[look.cell(label, bold=True), look.cell(value)] for label, value in fields],
                     [45 * mm, BODY - 45 * mm],
                     [("BACKGROUND", (0, 0), (-1, -1), look.tint), ("TOPPADDING", (0, 0), (-1, -1), 3),
                      ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (0, -1), 4 * mm)])
    flowables = [top, Spacer(1, 5 * mm),
                 Paragraph(t("TULOREKISTERIOTE", "INCOMES REGISTER EXTRACT"), look.styles["h2"]), details,
                 Spacer(1, 4 * mm)]
    for i, (name, business_id, payments) in enumerate(payers):
        section_title = t("Maksetut palkat", "Wages paid") if i == 0 else None
        flowables += payer_block(f"{name}, {business_id}", payments, section_title)
    if benefits:  # the case scripts' layout of this section is assumed too (README)
        flowables += [Spacer(1, 4 * mm),
                      *payer_block("Kela (TEST)", benefits, t("Maksetut etuudet", "Benefits paid"))]

    def running_line(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(MARGIN, 14 * mm, t("Tulorekisteriote", "Incomes Register extract"))
        canvas.drawRightString(A4[0] - MARGIN, 14 * mm, f"{t('Aikaväli', 'Period')}: {period}")
        canvas.restoreState()

    _write(docs, t(filename_fi, filename_en), t("Tulorekisteriote", "Incomes Register extract"), footer_id, flowables,
           A4, _single(), extra=running_line)


# --- writing ------------------------------------------------------------------------------------------
class _NumberedCanvas(Canvas):
    """Writes "n (N)" at the top right of every page once the page count is known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._page_states = []

    def showPage(self):
        self._page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._page_states)
        for number, state in enumerate(self._page_states, start=1):
            self.__dict__.update(state)
            width, height = self._pagesize
            self.setFont("Helvetica", 8.5)
            self.setFillColor(GREY)
            self.drawRightString(width - MARGIN, height - 15 * mm, f"{number} ({total})")
            super().showPage()
        super().save()


def _marks(docs, footer_id):
    """TEST band, footer and a light diagonal watermark on every page, as in the case scripts."""

    def draw(canvas, doc):
        width, height = doc.pagesize
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#B00020"))
        canvas.rect(0, height - 9 * mm, width, 9 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawCentredString(width / 2, height - 6 * mm, docs.t(
            "TESTIASIAKIRJA - TEST DOCUMENT - EI OIKEA ASIAKIRJA",
            "TEST DOCUMENT - NOT A REAL DOCUMENT - UNOFFICIAL ENGLISH TRANSLATION"))
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.setFont("Helvetica", 7.5)
        footer = docs.t("Kaikki tiedot ovat keksittyjä. All data is fictional.", "All data is fictional.")
        canvas.drawString(MARGIN, 10 * mm, f"{footer}  {footer_id}")
        canvas.setFillColor(colors.black)
        canvas.setFillAlpha(0.06)
        canvas.setFont("Helvetica-Bold", 120)
        canvas.translate(width / 2, height / 2)
        canvas.rotate(35)
        canvas.drawCentredString(0, -40, "TEST")
        canvas.restoreState()

    return draw


def _write(docs, filename, title, footer_id, flowables, pagesize, templates, *, extra=None):
    out_dir = docs.OUT / "alt-layout"
    if docs.LANG == "en":
        out_dir /= "en"
    out_dir.mkdir(parents=True, exist_ok=True)
    marks = _marks(docs, footer_id)

    def on_page(canvas, doc):
        marks(canvas, doc)
        if extra:
            extra(canvas, doc)

    doc = BaseDocTemplate(
        str(out_dir / filename), pagesize=pagesize, title=f"{title} (TEST)", author="rAIndeer synthetic test fixture",
        subject="TEST DOCUMENT - all data is fictional", creator="evals/fixtures/documents/make_alt_layouts.py",
        invariant=1,
    )
    doc.addPageTemplates([PageTemplate(name, frames, onPage=on_page, pagesize=pagesize, autoNextPageTemplate=after)
                          for name, frames, after in templates])
    doc.build(flowables, canvasmaker=_NumberedCanvas)
    print(f"wrote {(out_dir / filename).relative_to(HERE)}")


def write(docs, filename, title, footer_id, story):
    flowables, pagesize, templates = LAYOUTS[footer_id[:7]](story)
    _write(docs, filename, title, footer_id, flowables, pagesize, templates)


def load(case):
    spec = importlib.util.spec_from_file_location(case.replace("-", "_"), HERE / case / "make_student_documents.py")
    docs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(docs)
    return docs


if __name__ == "__main__":
    for case in CASES:
        docs = load(case)
        record(docs)
        docs.render("fi")
        docs.render("en")
