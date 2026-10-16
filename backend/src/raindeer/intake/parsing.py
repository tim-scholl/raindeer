"""Parsing a document file (ADR-0015): the text layer per page, image pages, page images.

pypdfium2 reads a PDF's text layer page by page; a page with less text than
`IMAGE_PAGE_MIN_CHARS` is an image page and goes to OCR (`raindeer.intake.ocr`). An uploaded JPEG
or PNG is one image page. Image pages are handed on as greyscale PNGs: PDF pages rendered at
`RENDER_DPI`, uploaded images turned upright by their EXIF orientation and re-encoded without
their metadata (camera, location). Both are capped at `MAX_IMAGE_EDGE` pixels.

Everything here is synchronous and CPU-bound; callers run it off the event loop. Errors that
mean the file can't be read raise an `UnreadableDocumentError`, which the intake job turns into
the failure reason `unreadable`.
"""

import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from io import BytesIO
from typing import Final, Literal

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image, ImageOps

from raindeer.commands.register_document import MAX_PAGES, DocumentMime
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.llm.types import ImagePart

# Non-whitespace characters. The golden set's thinnest born-digital page has 252 (a register
# extract's cover page) and every scan page 0 (task 3.7).
IMAGE_PAGE_MIN_CHARS: Final = 50
RENDER_DPI: Final = 200
# Longest edge of a page image; an A4 page at 200 DPI is 1654 x 2339.
MAX_IMAGE_EDGE: Final = 2400
# An uploaded image's size before decoding; a 50-megapixel phone photo still fits.
MAX_IMAGE_PIXELS: Final = 64_000_000
# Level 9 gave the same bytes on macOS arm64 and Linux x86_64 for the golden scans (task 3.7),
# so cassettes recorded on one replay on the other; levels 1 to 6 did not.
_PNG_COMPRESS_LEVEL: Final = 9

_POINTS_PER_INCH: Final = 72
_IMAGE_FORMATS: Final[dict[str, str]] = {"image/jpeg": "JPEG", "image/png": "PNG"}

# PDFium is not thread-safe; every use in the process goes through this lock (uploads too).
PDFIUM_LOCK = threading.Lock()


class UnreadableDocumentError(Exception):
    """The file can't be parsed; the document fails with `unreadable`. `code` says why."""

    failure_reason: Final = DocumentFailureReason.UNREADABLE
    code: str = "unreadable"

    def __init__(self) -> None:
        super().__init__(self.code)


class EncryptedPdfError(UnreadableDocumentError):
    code = "encrypted_pdf"


class TooManyPagesError(UnreadableDocumentError):
    code = "too_many_pages"


class CorruptFileError(UnreadableDocumentError):
    code = "corrupt_file"


class ImageTooLargeError(UnreadableDocumentError):
    code = "image_too_large"


@dataclass(frozen=True)
class ParsedPage:
    index: int
    text: str = field(repr=False)
    # Too little text: the page goes to OCR.
    is_image: bool


@dataclass(frozen=True)
class ParsedDocument:
    mime: DocumentMime
    pages: tuple[ParsedPage, ...]

    @property
    def image_pages(self) -> tuple[int, ...]:
        return tuple(page.index for page in self.pages if page.is_image)


@dataclass(frozen=True)
class PageImage:
    index: int
    data: bytes = field(repr=False)
    media_type: Literal["image/png"] = "image/png"

    def part(self) -> ImagePart:
        return ImagePart(self.media_type, self.data)


def parse(data: bytes, mime: DocumentMime) -> ParsedDocument:
    """The pages of a PDF or an uploaded image, with their text layer."""
    if mime == "application/pdf":
        return ParsedDocument(mime, _pdf_pages(data))
    _open_image(data, mime).close()
    return ParsedDocument(mime, (ParsedPage(0, "", is_image=True),))


def page_images(data: bytes, mime: DocumentMime, indices: Sequence[int]) -> list[PageImage]:
    """PNGs of the pages at `indices`, in that order. An uploaded image has only page 0."""
    if mime == "application/pdf":
        return _rendered_pages(data, indices)
    if any(index != 0 for index in indices):
        raise IndexError("an uploaded image has only page 0")
    if not indices:
        return []
    with _open_image(data, mime) as image:
        try:
            upright = ImageOps.exif_transpose(image)
        except (OSError, SyntaxError, ValueError):
            raise CorruptFileError from None  # a malformed EXIF block
        png = _png(_capped(upright.convert("L")))
    return [PageImage(0, png) for _ in indices]


def _open_pdf(data: bytes) -> pypdfium2.PdfDocument:
    """The open PDF; refuses encrypted (open or permissions password) and broken files.
    Call with `PDFIUM_LOCK` held."""
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        if error.err_code == pdfium.FPDF_ERR_PASSWORD:
            raise EncryptedPdfError from None
        raise CorruptFileError from None
    # -1: no security handler. An owner password alone still encrypts the content.
    if pdfium.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
        pdf.close()
        raise EncryptedPdfError
    pages = len(pdf)
    if pages < 1:
        pdf.close()
        raise CorruptFileError
    if pages > MAX_PAGES:
        pdf.close()
        raise TooManyPagesError
    return pdf


def _pdf_pages(data: bytes) -> tuple[ParsedPage, ...]:
    with PDFIUM_LOCK:
        pdf = _open_pdf(data)
        try:
            pages = []
            for index in range(len(pdf)):
                page = pdf[index]
                textpage = page.get_textpage()
                text = str(textpage.get_text_range())
                textpage.close()
                page.close()
                text = text.replace("\r\n", "\n").replace("\r", "\n")
                is_image = len("".join(text.split())) < IMAGE_PAGE_MIN_CHARS
                pages.append(ParsedPage(index, text, is_image=is_image))
        finally:
            pdf.close()
    return tuple(pages)


def _rendered_pages(data: bytes, indices: Sequence[int]) -> list[PageImage]:
    with PDFIUM_LOCK:
        pdf = _open_pdf(data)
        try:
            images = []
            for index in indices:
                if not 0 <= index < len(pdf):
                    raise IndexError(f"page {index} of {len(pdf)}")
                page = pdf[index]
                longest = max(float(page.get_width()), float(page.get_height()))
                if longest <= 0:
                    page.close()
                    raise CorruptFileError
                scale = min(RENDER_DPI / _POINTS_PER_INCH, MAX_IMAGE_EDGE / longest)
                # Greyscale from PDFium, so a scan's pixels are the decoded JPEG's (task 3.7).
                bitmap = page.render(scale=scale, grayscale=True)
                image = bitmap.to_pil().convert("L")
                # Closed here, under the lock; garbage collection would free it outside.
                bitmap.close()
                page.close()
                images.append((index, image))
        finally:
            pdf.close()
    # Encoding needs no PDFium, so it runs after the lock is released.
    return [PageImage(index, _png(_capped(image))) for index, image in images]


def _open_image(data: bytes, mime: DocumentMime) -> Image.Image:
    """The decoded image; refuses broken files and images over `MAX_IMAGE_PIXELS`."""
    expected = _IMAGE_FORMATS.get(mime)
    if expected is None:
        raise ValueError(f"unsupported document type {mime!r}")
    try:
        image = Image.open(BytesIO(data))
    except Image.DecompressionBombError:
        raise ImageTooLargeError from None
    except (OSError, SyntaxError, ValueError):
        raise CorruptFileError from None
    if image.format != expected:
        image.close()
        raise CorruptFileError
    # Checked from the header, before the pixels are decoded.
    if image.width * image.height > MAX_IMAGE_PIXELS:
        image.close()
        raise ImageTooLargeError
    try:
        image.load()
    except (OSError, SyntaxError, ValueError):
        image.close()
        raise CorruptFileError from None
    return image


def _capped(image: Image.Image) -> Image.Image:
    longest = max(image.size)
    if longest <= MAX_IMAGE_EDGE:
        return image
    size = (
        max(1, round(image.width * MAX_IMAGE_EDGE / longest)),
        max(1, round(image.height * MAX_IMAGE_EDGE / longest)),
    )
    return image.resize(size, Image.Resampling.LANCZOS)


def _png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    # No ICC profile: Pillow would copy an uploaded photo's (colour) profile from `info`.
    image.save(buffer, format="PNG", compress_level=_PNG_COMPRESS_LEVEL, icc_profile=None)
    return buffer.getvalue()
