"""A draft's stored body as a DOCX or PDF letter in its spec's layout (task 7.15, ADR-0025).

The body is the source: every line of it is one line of the letter, so the file says what the
draft view shows. The layout comes from the spec's template in the letter's language: its first
line is the title, and a fixed line of it that starts a section (after a blank line, followed by
text, with no placeholder, no blank to fill in and no list mark) is a heading. A body line is set
as a heading only where the template has it: equal to one and after a blank line. A type without
a spec gets its title and plain text.

Each page's footer says the letter was prepared with rAIndeer and that the user submits it. The
files carry no author and nothing is stored. Both are A4. The PDF embeds the Vera font reportlab
ships, so the letter's text reads back as text; a character outside Vera (Sámi ŋ and ŧ, Polish,
CJK) is written without an error but shows no glyph. Control characters XML can't hold are left
out of both files.
"""

import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from io import BytesIO
from types import MappingProxyType
from typing import Final, Literal
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Mm, Pt
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer

from raindeer.domain.drafts import DraftType
from raindeer.domain.kinds import Locale
from raindeer.drafts.catalog import PLACEHOLDER, DraftSpec

# Working text for the owner's sign-off (STATUS.md, "Needs owner review").
EXPORT_NOTE: Final = MappingProxyType(
    {
        Locale.FI: "Laadittu rAIndeer-palvelulla. Lähetät kirjeen itse.",
        Locale.SV: "Upprättad med rAIndeer. Du skickar in brevet själv.",
        Locale.EN: "Prepared with rAIndeer. You submit the letter yourself.",
    }
)

BlockKind = Literal["title", "heading", "text", "blank"]

# Characters XML 1.0 can't hold: DOCX refuses them, and reportlab drops them.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


@dataclass(frozen=True)
class Block:
    """One line of the letter and how it is set."""

    kind: BlockKind
    text: str


def _is_heading_line(line: str) -> bool:
    return bool(line) and not (PLACEHOLDER.search(line) or "___" in line or line.startswith("- "))


def template_headings(spec: DraftSpec, language: Locale) -> frozenset[str]:
    """The template's section headings in `language`, the title left out."""
    lines = [*spec.templates[language].splitlines(), ""]
    return frozenset(
        lines[i]
        for i in range(1, len(lines) - 1)
        if lines[i - 1] == "" and lines[i + 1] != "" and _is_heading_line(lines[i])
    )


def letter_blocks(body: str, headings: frozenset[str]) -> list[Block]:
    """The body's lines, in order: the first is the title."""
    blocks: list[Block] = []
    for index, line in enumerate(body.splitlines()):
        kind: BlockKind
        if index == 0:
            kind = "title"
        elif not line.strip():
            kind = "blank"
        elif line in headings and blocks[-1].kind == "blank":
            kind = "heading"
        else:
            kind = "text"
        blocks.append(Block(kind=kind, text=line))
    return blocks


def _blocks(body: str, spec: DraftSpec | None, language: Locale) -> list[Block]:
    headings: frozenset[str] = frozenset()
    if spec is not None and language in spec.templates:
        headings = template_headings(spec, language)
    return letter_blocks(_NOT_XML.sub("", body), headings)


def export_name(draft_type: DraftType, day: date, extension: str) -> str:
    """The file name: the type and the export day, never anything about the user."""
    return f"{draft_type.value}-{day.isoformat()}.{extension}"


# --- DOCX ------------------------------------------------------------------------------------


def letter_docx(body: str, spec: DraftSpec | None, language: Locale) -> bytes:
    blocks = _blocks(body, spec, language)
    document = Document()
    # python-docx's template is US Letter; a Finnish letter is A4, as the PDF.
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(20)
    section.top_margin = section.bottom_margin = Mm(20)
    normal = document.styles["Normal"].paragraph_format
    normal.space_before = Pt(0)
    normal.space_after = Pt(0)
    for block in blocks:
        paragraph = document.add_paragraph()
        if block.kind == "blank":
            continue
        run = paragraph.add_run(block.text)
        if block.kind in ("title", "heading"):
            run.bold = True
        if block.kind == "title":
            run.font.size = Pt(14)
    footer = section.footer.paragraphs[0]
    footer.text = EXPORT_NOTE[language]
    # python-docx's template names itself as author and comment; the letter names no one.
    properties = document.core_properties
    properties.title = blocks[0].text if blocks else ""
    properties.author = ""
    properties.last_modified_by = ""
    properties.comments = ""
    out = BytesIO()
    document.save(out)
    return out.getvalue()


# --- PDF -------------------------------------------------------------------------------------

_FONT = "RaindeerVera"
_FONT_BOLD = "RaindeerVera-Bold"
_MARGIN = 20 * mm


@cache
def _register_fonts() -> None:
    # Vera.ttf and VeraBd.ttf come with reportlab and are found on its font path.
    pdfmetrics.registerFont(TTFont(_FONT, "Vera.ttf"))
    pdfmetrics.registerFont(TTFont(_FONT_BOLD, "VeraBd.ttf"))


@cache
def _styles() -> dict[BlockKind, ParagraphStyle]:
    text = ParagraphStyle("letter-text", fontName=_FONT, fontSize=10.5, leading=14)
    return {
        "title": ParagraphStyle(
            "letter-title", parent=text, fontName=_FONT_BOLD, fontSize=14, leading=18
        ),
        "heading": ParagraphStyle("letter-heading", parent=text, fontName=_FONT_BOLD),
        "text": text,
        "blank": text,
    }


def letter_pdf(body: str, spec: DraftSpec | None, language: Locale) -> bytes:
    _register_fonts()
    styles = _styles()
    blocks = _blocks(body, spec, language)
    note = EXPORT_NOTE[language]

    def footer(canvas: Canvas, _: SimpleDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont(_FONT, 8)
        canvas.drawString(_MARGIN, _MARGIN / 2, note)
        canvas.restoreState()

    flowables: list[Flowable] = [
        Spacer(1, styles["text"].leading)
        if block.kind == "blank"
        # Paragraph reads its text as markup: the user's < and & are escaped to stay text.
        else Paragraph(escape(block.text), styles[block.kind])
        for block in blocks
    ]
    out = BytesIO()
    document = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
        title=blocks[0].text if blocks else "",
        author="",
        creator="rAIndeer",
        producer="rAIndeer",
        # No creation time or random id in the file: the same letter gives the same bytes.
        invariant=True,
    )
    document.build(flowables, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
