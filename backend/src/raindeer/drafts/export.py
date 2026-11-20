"""A draft's stored body as a DOCX or PDF letter in its spec's layout (task 7.15, ADR-0025).

The body is the source: every line of it is one line of the letter, so the file says what the
draft view shows. The layout comes from the spec's template in the letter's language: its first
line is the title, and a fixed line of it that starts a section (after a blank line, followed by
text, with no placeholder, no blank to fill in and no list mark) is a heading. A body line is set
as a heading only where the template has it: equal to one and after a blank line. A type without
a spec gets its title and plain text.

Each page's footer says the letter was prepared with rAIndeer and that the user submits it. The
files carry no author and nothing is stored. Both are A4. The PDF embeds DejaVu Sans and its bold
face, bundled in `fonts/` with their licence (task 9.7): extended Latin with the Sámi and Polish
letters, Greek and Cyrillic, read back as text. A character outside them (CJK, say) is written
without an error but shows no glyph; `missing_characters` names those, so the draft view can
point to the DOCX, which leaves the glyphs to the reader's fonts. The DOCX is proofed in the
letter's language. Control characters, DEL and the C1 controls are left out of both files.
"""

import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal
from xml.sax.saxutils import escape

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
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

# Characters XML 1.0 can't hold: DOCX refuses them, and reportlab drops them. DEL and the C1
# controls are allowed but invisible, with no glyph in the font, so they go too; U+0085 is a line
# break to `splitlines`.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f\ufffe\uffff]")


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


# The proofing language of a letter in each locale.
DOCX_LANGUAGE: Final = MappingProxyType(
    {Locale.FI: "fi-FI", Locale.SV: "sv-SE", Locale.EN: "en-GB"}
)
# Not among python-docx's named relationship types.
_STYLES_WITH_EFFECTS: Final = (
    "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects"
)


def _set_language(document: DocxDocument, tag: str) -> None:
    """Replace the template's en-US: the default run language and the theme's font language."""
    lang = document.styles.element.find(
        f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}/{qn('w:lang')}"
    )
    if lang is not None:
        lang.set(qn("w:val"), tag)
        lang.set(qn("w:eastAsia"), tag)
    theme_lang = document.settings.element.find(qn("w:themeFontLang"))
    if theme_lang is not None:
        theme_lang.set(qn("w:val"), tag)
    # The template also carries Word 2010's copy of the styles, stylesWithEffects, with its own
    # en-US. Word reads styles.xml without it, so the copy is dropped rather than kept in step.
    for r_id, rel in list(document.part.rels.items()):
        if rel.reltype == _STYLES_WITH_EFFECTS:
            document.part.drop_rel(r_id)


def letter_docx(body: str, spec: DraftSpec | None, language: Locale) -> bytes:
    blocks = _blocks(body, spec, language)
    document = Document()
    _set_language(document, DOCX_LANGUAGE[language])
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

_FONT = "RaindeerDejaVuSans"
_FONT_BOLD = "RaindeerDejaVuSans-Bold"
_FONTS_DIR: Final = Path(__file__).resolve().parent / "fonts"
_FONT_FILES: Final = {_FONT: "DejaVuSans.ttf", _FONT_BOLD: "DejaVuSans-Bold.ttf"}
_MARGIN = 20 * mm


@cache
def _fonts() -> dict[str, TTFont]:
    """DejaVu Sans and its bold face, registered with reportlab once."""
    fonts = {name: TTFont(name, str(_FONTS_DIR / file)) for name, file in _FONT_FILES.items()}
    for font in fonts.values():
        pdfmetrics.registerFont(font)
    return fonts


def _block_font(kind: BlockKind) -> str:
    return _FONT_BOLD if kind in ("title", "heading") else _FONT


def missing_characters(body: str, spec: DraftSpec | None, language: Locale) -> list[str]:
    """The characters the PDF can't show, each once, in the order the letter has them.

    Each line is checked against the face that sets it: the title and headings in bold.
    """
    fonts = _fonts()
    missing: dict[str, None] = {}
    for block in _blocks(body, spec, language):
        glyphs = fonts[_block_font(block.kind)].face.charToGlyph
        for char in block.text:
            # Whitespace is laid out as space, never drawn as a glyph.
            if not char.isspace() and glyphs.get(ord(char), 0) == 0:
                missing[char] = None
    return list(missing)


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
    _fonts()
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
