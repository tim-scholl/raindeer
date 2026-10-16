"""A scan of a born-digital PDF: rasterised, slightly rotated, softened, speckled, JPEG.

Every random choice comes from a generator seeded with the document id and page number, so the
same PDF always gives the same scan on one machine. The scan is an image-only PDF (no text
layer), one JPEG per page, like a flatbed scanner's output.
"""

import hashlib
import random
from io import BytesIO

import pypdfium2
from PIL import Image, ImageChops, ImageFilter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

DPI = 150
JPEG_QUALITY = 55
MAX_ROTATION_DEGREES = 1.2
# Paper isn't white: the lightest grey after scanning.
PAPER_WHITE = 238
NOISE_AMPLITUDE = 28
# Bump when the degradation steps change, so committed scans show up as stale.
SCAN_VERSION = 1
SCAN_PARAMETERS = {
    "version": SCAN_VERSION,
    "dpi": DPI,
    "jpeg_quality": JPEG_QUALITY,
    "max_rotation_degrees": MAX_ROTATION_DEGREES,
    "paper_white": PAPER_WHITE,
    "noise_amplitude": NOISE_AMPLITUDE,
}


def _rng(seed: str, page: int) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{page}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def degrade(image: Image.Image, rng: random.Random) -> Image.Image:
    """Rotate, blur, tone and speckle a greyscale page image."""
    angle = rng.uniform(-MAX_ROTATION_DEGREES, MAX_ROTATION_DEGREES)
    image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    image = image.filter(ImageFilter.GaussianBlur(radius=0.6))
    image = image.point(lambda value: value * PAPER_WHITE // 255)
    # Python's generator, not Pillow's effect_noise, which isn't seedable.
    noise = Image.frombytes("L", image.size, rng.randbytes(image.width * image.height))
    noise = noise.point(lambda value: value * NOISE_AMPLITUDE // 255)
    return ImageChops.subtract(image, noise)


def _page_images(pdf: bytes) -> list[tuple[Image.Image, tuple[float, float]]]:
    document = pypdfium2.PdfDocument(pdf)
    try:
        pages = []
        for index in range(len(document)):
            page = document[index]
            size = (float(page.get_width()), float(page.get_height()))
            bitmap = page.render(scale=DPI / 72, grayscale=True)
            pages.append((bitmap.to_pil().convert("L"), size))
            page.close()
        return pages
    finally:
        document.close()


def scan_pdf(pdf: bytes, seed: str) -> bytes:
    """The scanned version of `pdf`; `seed` (the document id) fixes the noise."""
    buffer = BytesIO()
    canvas = Canvas(buffer, invariant=1, pageCompression=0)
    for number, (image, size) in enumerate(_page_images(pdf)):
        scanned = degrade(image, _rng(seed, number))
        jpeg = BytesIO()
        scanned.save(jpeg, format="JPEG", quality=JPEG_QUALITY, optimize=False)
        jpeg.seek(0)
        canvas.setPageSize(size)
        canvas.drawImage(ImageReader(jpeg), 0, 0, width=size[0], height=size[1])
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
