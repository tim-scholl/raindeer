"""Parsing (task 3.7): text layer per page, image pages, rendering, typed unreadable errors."""

from io import BytesIO

import pytest
from PIL import Image, ImageCms
from reportlab.lib.pagesizes import A3, A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from raindeer.commands.register_document import MAX_PAGES
from raindeer.domain.statuses import DocumentFailureReason
from raindeer.intake import parsing
from raindeer.intake.parsing import (
    IMAGE_PAGE_MIN_CHARS,
    MAX_IMAGE_EDGE,
    CorruptFileError,
    EncryptedPdfError,
    ImageTooLargeError,
    TooManyPagesError,
    UnreadableDocumentError,
    page_images,
    parse,
)

TEXT = "TEST Palkkalaskelma, bruttopalkka 2 345,67 euroa, maksupäivä 14.8.2026."
EXIF_ORIENTATION = 0x0112
EXIF_GPS_IFD = 0x8825


def _pdf(
    pages: list[str | Image.Image],
    *,
    size: tuple[float, float] = A4,
    encrypt: StandardEncryption | None = None,
) -> bytes:
    """A PDF with one page per item: a line of text, or an image filling the page."""
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=size, invariant=1, encrypt=encrypt)
    for page in pages:
        if isinstance(page, str):
            canvas.drawString(72, size[1] - 72, page)
        else:
            canvas.drawImage(ImageReader(page), 0, 0, width=size[0], height=size[1])
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _picture(width: int = 200, height: int = 100) -> Image.Image:
    """Black left half, white right half, so a rotation shows in the pixels."""
    image = Image.new("RGB", (width, height), "white")
    image.paste((0, 0, 0), (0, 0, width // 2, height))
    return image


def _encoded(image: Image.Image, fmt: str, **options: object) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format=fmt, **options)
    return buffer.getvalue()


def _png(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    assert image.format == "PNG"
    return image


# --- Text layer and image pages ---


def test_a_text_page_keeps_its_text_and_is_not_an_image_page() -> None:
    document = parse(_pdf([TEXT]), "application/pdf")

    (page,) = document.pages
    assert page.index == 0
    assert TEXT in page.text
    assert not page.is_image
    assert document.image_pages == ()


def test_a_page_without_text_is_an_image_page() -> None:
    document = parse(_pdf([TEXT, _picture()]), "application/pdf")

    assert [page.is_image for page in document.pages] == [False, True]
    assert document.pages[1].text == ""
    assert document.image_pages == (1,)


def test_a_page_with_less_text_than_the_threshold_is_an_image_page() -> None:
    short = "x" * (IMAGE_PAGE_MIN_CHARS - 1)
    enough = " ".join("x" * IMAGE_PAGE_MIN_CHARS)  # spaces don't count
    document = parse(_pdf([short, enough]), "application/pdf")

    assert [page.is_image for page in document.pages] == [True, False]


def test_line_endings_are_newlines() -> None:
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    canvas.drawString(72, 700, "TEST first line")
    canvas.drawString(72, 680, "TEST second line")
    canvas.save()

    (page,) = parse(buffer.getvalue(), "application/pdf").pages

    # pypdfium2 ends lines with \r\n; the parser hands on plain newlines.
    assert page.text == "TEST first line\nTEST second line"


def test_an_uploaded_image_is_one_image_page() -> None:
    for mime, fmt in (("image/png", "PNG"), ("image/jpeg", "JPEG")):
        document = parse(_encoded(_picture(), fmt), mime)  # type: ignore[arg-type]

        (page,) = document.pages
        assert page.is_image
        assert page.text == ""
        assert document.mime == mime


def test_the_page_text_is_left_out_of_the_repr() -> None:
    document = parse(_pdf([TEXT]), "application/pdf")

    assert "Palkkalaskelma" not in repr(document)


# --- Rendering ---


def test_a_pdf_page_renders_to_a_greyscale_png_at_200_dpi() -> None:
    data = _pdf([TEXT, _picture()])
    (image,) = page_images(data, "application/pdf", [1])

    assert image.index == 1
    assert image.media_type == "image/png"
    rendered = _png(image.data)
    assert rendered.mode == "L"
    assert rendered.size == (1654, 2339)  # A4 at 200 DPI


def test_a_large_page_is_capped_at_the_longest_edge() -> None:
    data = _pdf([_picture()], size=A3)
    (image,) = page_images(data, "application/pdf", [0])

    assert max(_png(image.data).size) == MAX_IMAGE_EDGE


def test_pages_render_in_the_order_asked() -> None:
    data = _pdf([_picture(), TEXT, _picture()])
    images = page_images(data, "application/pdf", [2, 0])

    assert [image.index for image in images] == [2, 0]


def test_rendering_is_deterministic() -> None:
    data = _pdf([_picture()])

    first = page_images(data, "application/pdf", [0])
    second = page_images(data, "application/pdf", [0])
    assert first == second


def test_an_uploaded_jpeg_is_turned_upright_by_its_exif_orientation() -> None:
    exif = Image.Exif()
    exif[EXIF_ORIENTATION] = 6  # stored rotated: turn 90 degrees clockwise to show it
    data = _encoded(_picture(200, 100), "JPEG", exif=exif.tobytes(), quality=95)

    (image,) = page_images(data, "image/jpeg", [0])

    upright = _png(image.data)
    assert upright.size == (100, 200)
    # The black left half ends up on top after the turn.
    assert upright.getpixel((50, 20)) < 64
    assert upright.getpixel((50, 180)) > 192


def test_an_uploaded_image_loses_its_metadata() -> None:
    exif = Image.Exif()
    exif[EXIF_ORIENTATION] = 1
    exif[0x010F] = "TEST camera maker"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    data = _encoded(_picture(), "JPEG", exif=exif.tobytes(), icc_profile=profile)

    (image,) = page_images(data, "image/jpeg", [0])

    assert b"TEST camera maker" not in image.data
    info = _png(image.data).info
    assert "exif" not in info
    assert "icc_profile" not in info


def test_a_large_uploaded_image_is_capped_at_the_longest_edge() -> None:
    data = _encoded(_picture(3000, 1500), "PNG")

    (image,) = page_images(data, "image/png", [0])

    assert _png(image.data).size == (MAX_IMAGE_EDGE, MAX_IMAGE_EDGE // 2)


def test_an_uploaded_image_has_only_page_zero() -> None:
    data = _encoded(_picture(), "PNG")

    with pytest.raises(IndexError):
        page_images(data, "image/png", [1])


# --- Unreadable files ---


@pytest.mark.parametrize(
    ("encryption"),
    [
        StandardEncryption("TEST-open", canPrint=1),
        # An owner password alone still encrypts the content.
        StandardEncryption("", ownerPassword="TEST-owner", canPrint=0),
    ],
    ids=["open-password", "owner-password-only"],
)
def test_an_encrypted_pdf_is_unreadable(encryption: StandardEncryption) -> None:
    data = _pdf([TEXT], encrypt=encryption)

    with pytest.raises(EncryptedPdfError) as caught:
        parse(data, "application/pdf")
    assert caught.value.code == "encrypted_pdf"


def test_a_pdf_over_the_page_limit_is_unreadable() -> None:
    data = _pdf(["TEST"] * (MAX_PAGES + 1))

    with pytest.raises(TooManyPagesError) as caught:
        parse(data, "application/pdf")
    assert caught.value.code == "too_many_pages"


def test_a_pdf_at_the_page_limit_parses() -> None:
    assert len(parse(_pdf(["TEST"] * MAX_PAGES), "application/pdf").pages) == MAX_PAGES


@pytest.mark.parametrize(
    ("data", "mime"),
    [
        (b"not a pdf at all", "application/pdf"),
        (b"%PDF-1.4\n%truncated", "application/pdf"),
        (b"\xff\xd8\xff\xe0 not a jpeg", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n not a png", "image/png"),
        (b"", "image/png"),
    ],
    ids=["junk", "truncated-pdf", "broken-jpeg", "broken-png", "empty"],
)
def test_a_corrupt_file_is_unreadable(data: bytes, mime: str) -> None:
    with pytest.raises(CorruptFileError) as caught:
        parse(data, mime)  # type: ignore[arg-type]
    assert caught.value.code == "corrupt_file"


def test_a_corrupt_image_is_unreadable_when_rendered_too() -> None:
    with pytest.raises(CorruptFileError):
        page_images(b"\x89PNG\r\n\x1a\n not a png", "image/png", [0])


def test_an_image_with_too_many_pixels_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(parsing, "MAX_IMAGE_PIXELS", 199 * 100)
    data = _encoded(_picture(200, 100), "PNG")

    with pytest.raises(ImageTooLargeError) as caught:
        parse(data, "image/png")
    assert caught.value.code == "image_too_large"
    with pytest.raises(ImageTooLargeError):
        page_images(data, "image/png", [0])


def test_every_unreadable_error_maps_to_the_unreadable_reason() -> None:
    for error_type in (EncryptedPdfError, TooManyPagesError, CorruptFileError, ImageTooLargeError):
        error = error_type()
        assert isinstance(error, UnreadableDocumentError)
        assert error.failure_reason is DocumentFailureReason.UNREADABLE


def test_an_unsupported_mime_type_is_refused() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        parse(b"GIF89a", "image/gif")  # type: ignore[arg-type]
