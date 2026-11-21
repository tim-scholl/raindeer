"""A draft's stored body as DOCX and PDF in its spec's layout (task 7.15, ADR-0025).

Each file is read back with the library that reads its format: python-docx for DOCX, pypdfium2
for PDF. The bodies are rendered from the repository's specs, so the layout is checked on the
letters the product writes.
"""

import ctypes
import zipfile
from collections.abc import Callable
from datetime import date
from io import BytesIO

import pypdfium2
import pypdfium2.raw as pdfium
import pytest
from docx import Document
from docx.oxml.ns import qn

from raindeer.domain.drafts import DraftType
from raindeer.domain.kinds import BenefitCode, Locale
from raindeer.drafts.catalog import DraftSpec, load_draft_specs
from raindeer.drafts.export import (
    EXPORT_NOTE,
    Block,
    export_name,
    letter_blocks,
    letter_docx,
    letter_pdf,
    missing_characters,
    template_headings,
)
from raindeer.drafts.render import render_body

SPECS = load_draft_specs()
APPEAL = SPECS[DraftType.APPEAL]
RECONSIDERATION = SPECS[DraftType.RECONSIDERATION_REQUEST]
SLOTS = {"decision.decision_date": date(2026, 9, 28)}

FINNISH_APPEAL = render_body(
    APPEAL,
    Locale.FI,
    {
        "demand": "TEST Vaadin, että päätös kumotaan.",
        "grounds": "TEST Asumistuen määrä on laskettu väärin (938/2014, 34 §).",
        "own_words": "TEST Omat sanani: hakemukseni oli täydellinen.",
        "attachments": "- TEST palkkatodistus",
    },
    SLOTS,
    BenefitCode.HOUSING_ALLOWANCE,
)
SWEDISH_RECONSIDERATION = render_body(
    RECONSIDERATION,
    Locale.SV,
    {
        "demand": "TEST Jag yrkar att beslutet rättas.",
        "grounds": "TEST Förmånen är för låg, och jag har lämnat alla uppgifter i tid.",
    },
    SLOTS,
    min(RECONSIDERATION.benefits()),
)
LETTERS = [
    pytest.param(FINNISH_APPEAL, APPEAL, Locale.FI, id="fi-appeal"),
    pytest.param(SWEDISH_RECONSIDERATION, RECONSIDERATION, Locale.SV, id="sv-reconsideration"),
]


def _flat(text: str) -> str:
    """Whitespace as one space: a PDF breaks long lines where the letter has a space."""
    return " ".join(text.split())


def _docx_text(data: bytes) -> tuple[list[str], str]:
    document = Document(BytesIO(data))
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    footer = "\n".join(p.text for p in document.sections[0].footer.paragraphs)
    return paragraphs, footer


def _pdf_pages(data: bytes) -> list[str]:
    pdf = pypdfium2.PdfDocument(data)
    try:
        return [page.get_textpage().get_text_range() for page in pdf]
    finally:
        pdf.close()


def _pdf_font_names(data: bytes) -> set[str]:
    """The base font names of the text on every page, as pdfium reads them."""
    names: set[str] = set()
    pdf = pypdfium2.PdfDocument(data)
    try:
        for page in pdf:
            for index in range(pdfium.FPDFPage_CountObjects(page.raw)):
                obj = pdfium.FPDFPage_GetObject(page.raw, index)
                if pdfium.FPDFPageObj_GetType(obj) != pdfium.FPDF_PAGEOBJ_TEXT:
                    continue
                font = pdfium.FPDFTextObj_GetFont(obj)
                name = ctypes.create_string_buffer(128)
                pdfium.FPDFFont_GetBaseFontName(font, name, len(name))
                names.add(name.value.decode())
    finally:
        pdf.close()
    return names


# --- Layout ----------------------------------------------------------------------------------


def test_an_appeals_headings_are_its_templates_section_lines() -> None:
    assert template_headings(APPEAL, Locale.FI) == {
        "Valittaja",
        "Päätös, johon haen muutosta",
        "Vaatimukset",
        "Perustelut",
        "Liitteet",
        "Päiväys ja allekirjoitus",
    }


@pytest.mark.parametrize("spec", list(SPECS.values()), ids=lambda s: s.type)
@pytest.mark.parametrize("language", [Locale.FI, Locale.SV])
def test_every_spec_has_headings_and_no_filled_line_among_them(
    spec: DraftSpec, language: Locale
) -> None:
    headings = template_headings(spec, language)

    assert headings
    assert not any("{" in h or "___" in h or h.startswith("- ") for h in headings)
    # The title is the letter's first line, not one of its headings.
    assert spec.templates[language].splitlines()[0] not in headings


def test_the_body_is_read_as_title_headings_and_text() -> None:
    blocks = letter_blocks(FINNISH_APPEAL, template_headings(APPEAL, Locale.FI))

    assert blocks[0] == Block(kind="title", text="VALITUS")
    assert Block(kind="heading", text="Perustelut") in blocks
    assert (
        Block(kind="text", text="Vastaanottaja: Sosiaaliturva-asioiden muutoksenhakulautakunta")
        in blocks
    )
    assert Block(kind="text", text="Päätöksen päivämäärä: 28.9.2026") in blocks
    assert "\n".join(b.text for b in blocks) + "\n" == FINNISH_APPEAL


def test_a_heading_word_inside_a_paragraph_stays_text() -> None:
    body = "VALITUS\n\nPerustelut\nPerustelut\n"

    blocks = letter_blocks(body, frozenset({"Perustelut"}))

    # Only after a blank line is it a heading; the user's own line of the same words isn't.
    assert [b.kind for b in blocks] == ["title", "blank", "heading", "text"]


def test_without_a_spec_the_body_is_title_and_text() -> None:
    blocks = letter_blocks("TEST letter\n\nTEST line\n", frozenset())

    assert [b.kind for b in blocks] == ["title", "blank", "text"]


# --- DOCX ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "spec", "language"), LETTERS)
def test_the_docx_holds_the_body_and_the_note(body: str, spec: DraftSpec, language: Locale) -> None:
    paragraphs, footer = _docx_text(letter_docx(body, spec, language))

    assert "\n".join(paragraphs) + "\n" == body
    assert footer == EXPORT_NOTE[language]


def test_the_docx_sets_title_and_headings_in_bold() -> None:
    document = Document(BytesIO(letter_docx(FINNISH_APPEAL, APPEAL, Locale.FI)))
    by_text = {p.text: p for p in document.paragraphs}

    for text in ("VALITUS", "Perustelut", "Liitteet"):
        assert all(run.bold for run in by_text[text].runs)
    assert not any(run.bold for run in by_text["Etuus: yleinen asumistuki"].runs)


@pytest.mark.parametrize(
    ("language", "tag"), [(Locale.FI, "fi-FI"), (Locale.SV, "sv-SE"), (Locale.EN, "en-GB")]
)
def test_the_docx_is_proofed_in_the_letters_language(language: Locale, tag: str) -> None:
    data = letter_docx("TEST\n\nTEST\n", None, language)

    defaults = Document(BytesIO(data)).styles.element.find(qn("w:docDefaults"))
    assert defaults is not None
    lang = defaults.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}/{qn('w:lang')}")
    assert lang is not None
    assert lang.get(qn("w:val")) == tag
    # python-docx's template says en-US in three parts; none of them is left.
    with zipfile.ZipFile(BytesIO(data)) as package:
        assert not [name for name in package.namelist() if b"en-US" in package.read(name)]


def test_the_docx_names_no_author() -> None:
    properties = Document(BytesIO(letter_docx(FINNISH_APPEAL, APPEAL, Locale.FI))).core_properties

    assert properties.title == "VALITUS"
    assert properties.author == ""
    assert properties.last_modified_by == ""
    assert properties.comments == ""


# --- PDF -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "spec", "language"), LETTERS)
def test_the_pdf_holds_the_body_and_the_note(body: str, spec: DraftSpec, language: Locale) -> None:
    data = letter_pdf(body, spec, language)

    assert data.startswith(b"%PDF-")
    text = _flat(" ".join(_pdf_pages(data)))
    for line in body.splitlines():
        assert _flat(line) in text
    assert _flat(EXPORT_NOTE[language]) in text


def test_a_long_letter_runs_onto_more_pages_with_the_note_on_each() -> None:
    grounds = "\n".join(f"TEST perustelu numero {n}." for n in range(120))
    body = render_body(
        APPEAL,
        Locale.FI,
        {"demand": "TEST", "grounds": grounds},
        SLOTS,
        BenefitCode.HOUSING_ALLOWANCE,
    )

    pages = _pdf_pages(letter_pdf(body, APPEAL, Locale.FI))

    assert len(pages) >= 2
    assert all(_flat(EXPORT_NOTE[Locale.FI]) in _flat(page) for page in pages)
    assert "TEST perustelu numero 119." in _flat(" ".join(pages))


def test_markup_in_the_users_text_is_written_as_text() -> None:
    body = "TEST\n\nTEST <b>not bold</b> & <br/> a < b\n"

    text = _flat(" ".join(_pdf_pages(letter_pdf(body, None, Locale.FI))))

    assert "TEST <b>not bold</b> & <br/> a < b" in text


@pytest.mark.parametrize("write", [letter_docx, letter_pdf], ids=["docx", "pdf"])
def test_characters_outside_the_font_dont_fail_the_export(
    write: Callable[[str, DraftSpec | None, Locale], bytes],
) -> None:
    body = "TEST\n\nTEST \u2013 \u201clainaus\u201d \u20ac \u2713 \u6f22\u5b57 \U0001f600\n"

    data = write(body, None, Locale.FI)

    assert isinstance(data, bytes) and data


SAMI_AND_POLISH = "ŋŧđšžč ąęłńśźż ŊŦĐŠŽČ ĄĘŁŃŚŹŻ"


def test_the_pdf_shows_sami_and_polish_letters_in_dejavu() -> None:
    # The title is set in bold, the line below it in the regular face: both fonts are checked.
    body = f"TEST {SAMI_AND_POLISH}\n\nTEST {SAMI_AND_POLISH}\n"

    data = letter_pdf(body, None, Locale.FI)

    assert missing_characters(body, None, Locale.FI) == []
    assert _pdf_font_names(data) == {"DejaVuSans", "DejaVuSans-Bold"}
    text = " ".join(_pdf_pages(data))
    for letter in SAMI_AND_POLISH.replace(" ", ""):
        assert text.count(letter) == 2, letter


def test_a_character_the_font_lacks_is_named_and_the_pdf_still_exports() -> None:
    body = "TEST\n\nTEST ŋ 漢字 ł 漢\n"

    data = letter_pdf(body, None, Locale.FI)

    assert missing_characters(body, None, Locale.FI) == ["漢", "字"]
    text = _flat(" ".join(_pdf_pages(data)))
    # A character drawn as the missing glyph reads back as no text, so the round trip of the
    # Sámi and Polish letters above shows that each of them has its glyph.
    assert "ŋ" in text and "ł" in text
    assert "漢" not in text and "字" not in text


def test_the_missing_characters_follow_the_font_each_line_is_set_in() -> None:
    # U+1D5A0 is in DejaVu Sans but not in its bold face, which sets the title.
    sans_only = "\U0001d5a0"

    assert missing_characters(f"TEST {sans_only}\n\nTEST\n", None, Locale.FI) == [sans_only]
    assert missing_characters(f"TEST\n\nTEST {sans_only}\n", None, Locale.FI) == []


def test_whitespace_and_control_characters_are_never_missing() -> None:
    body = "TEST\n\n\tTEST\u00a0a\x01b\x7fc\x80d\x9fe\n"

    assert missing_characters(body, None, Locale.FI) == []


def test_control_characters_are_left_out_of_both_files() -> None:
    body = "TEST\n\nTEST a\x01b\x00c\x1fd\x7fe\x9ff\n"

    paragraphs, _ = _docx_text(letter_docx(body, None, Locale.FI))
    text = _flat(" ".join(_pdf_pages(letter_pdf(body, None, Locale.FI))))

    assert paragraphs == ["TEST", "", "TEST abcdef"]
    assert "TEST abcdef" in text


def test_a_line_of_spaces_is_a_blank_line() -> None:
    blocks = letter_blocks("TEST\n   \nPerustelut\n", frozenset({"Perustelut"}))

    assert [b.kind for b in blocks] == ["title", "blank", "heading"]


def test_both_files_are_a4() -> None:
    section = Document(BytesIO(letter_docx(FINNISH_APPEAL, APPEAL, Locale.FI))).sections[0]
    pdf = pypdfium2.PdfDocument(letter_pdf(FINNISH_APPEAL, APPEAL, Locale.FI))
    try:
        width, height = pdf[0].get_size()
    finally:
        pdf.close()

    assert section.page_width is not None and section.page_height is not None
    assert (round(section.page_width.mm), round(section.page_height.mm)) == (210, 297)
    # PDF points: 1/72 inch.
    assert (round(width * 25.4 / 72), round(height * 25.4 / 72)) == (210, 297)


def test_the_pdf_is_the_same_for_the_same_letter() -> None:
    first = letter_pdf(FINNISH_APPEAL, APPEAL, Locale.FI)

    assert letter_pdf(FINNISH_APPEAL, APPEAL, Locale.FI) == first


# --- The note and the file name ---------------------------------------------------------------


def test_the_note_is_in_every_locale() -> None:
    assert set(EXPORT_NOTE) == set(Locale)
    assert all("rAIndeer" in note for note in EXPORT_NOTE.values())


def test_the_file_is_named_by_type_and_date() -> None:
    assert export_name(DraftType.APPEAL, date(2026, 11, 6), "pdf") == "appeal-2026-11-06.pdf"
    assert (
        export_name(DraftType.RECONSIDERATION_REQUEST, date(2026, 1, 2), "docx")
        == "reconsideration_request-2026-01-02.docx"
    )
