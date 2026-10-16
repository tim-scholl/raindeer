"""OCR cassettes on the golden scans (task 3.7): recording, replay and word recall.

`just record-ocr` sends every image page of every golden scan (both designs of the register
extracts) through both OCR providers against the live gateway and writes one cassette per
provider and scan under evals/fixtures/llm/intake/ocr/. It also records hosted OCR on a TEST
page with an embedded picture, to show whether LiteLLM forwards `include_image_base64: false`.
pytest replays the cassettes (tests/intake/test_intake_ocr_cassettes.py).

Cassettes match a request by its body, so the page PNGs must come out byte for byte the same on
the recording machine and in CI. `pages.json` keeps each page's SHA-256 from the recording, so a
rendering difference fails a test with that message instead of as a cassette miss.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from io import BytesIO
from pathlib import Path
from typing import Final, get_args

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from raindeer.config import IntakeOcr, LlmReplayMode, Settings, get_settings
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, REPO_DIR
from raindeer.intake.ocr import HOSTED_OCR_CONTEXT, ocr_provider
from raindeer.intake.parsing import PageImage, page_images, parse
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import CallContext, OcrResult, PdfDocument

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "intake" / "ocr"
PAGES_FILE: Final = CASSETTES_DIR / "pages.json"
EMBEDDED_IMAGE_PDF: Final = REPO_DIR / "evals" / "fixtures" / "smoke" / "ocr-embedded-image.pdf"
EMBEDDED_IMAGE_CASSETTE: Final = CASSETTES_DIR / "hosted" / "embedded-image.json"
PROVIDERS: Final[tuple[IntakeOcr, ...]] = get_args(IntakeOcr)
RERECORD_HINT: Final = "just record-ocr (the owner's machine, gateway up)"

_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class ScanCase:
    """A golden scan and the born-digital PDF it was scanned from."""

    document_id: str
    scan: str
    twin: str

    @property
    def name(self) -> str:
        return self.scan.removesuffix(".pdf")


def scan_cases() -> list[ScanCase]:
    """Every golden scan, the second design's included, sorted by file name."""
    cases = []
    for document_id, golden in load_golden(GOLDEN_DIR).items():
        renderings = golden.renderings
        cases.append(ScanCase(document_id, renderings.scan, renderings.pdf))
        if renderings.restyled_scan is not None and renderings.restyled is not None:
            cases.append(ScanCase(document_id, renderings.restyled_scan, renderings.restyled))
    return sorted(cases, key=lambda case: case.scan)


@cache
def scan_pages(scan: str) -> tuple[PageImage, ...]:
    """The PNGs of a scan's image pages, as intake renders them."""
    data = (FIXTURES_DIR / scan).read_bytes()
    document = parse(data, "application/pdf")
    return tuple(page_images(data, "application/pdf", document.image_pages))


def twin_text(case: ScanCase) -> str:
    data = (FIXTURES_DIR / case.twin).read_bytes()
    return "\n".join(page.text for page in parse(data, "application/pdf").pages)


def page_hashes(pages: Sequence[PageImage]) -> list[str]:
    return [hashlib.sha256(page.data).hexdigest() for page in pages]


def read_page_hashes() -> dict[str, list[str]]:
    if not PAGES_FILE.exists():
        return {}
    data: dict[str, list[str]] = json.loads(PAGES_FILE.read_text(encoding="utf-8"))
    return data


def cassette_path(provider: IntakeOcr, case: ScanCase) -> Path:
    return CASSETTES_DIR / provider / f"{case.name}.json"


def word_recall(reference: str, text: str) -> float:
    """The share of the reference's words (case-folded, with repeats) that `text` contains."""
    expected = Counter(word.casefold() for word in _WORD.findall(reference))
    found = Counter(word.casefold() for word in _WORD.findall(text))
    total = sum(expected.values())
    if total == 0:
        return 1.0
    return sum(min(count, found[word]) for word, count in expected.items()) / total


def client(settings: Settings, mode: LlmReplayMode, cassette: Path) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


async def transcribe(
    settings: Settings, mode: LlmReplayMode, provider: IntakeOcr, case: ScanCase
) -> list[str]:
    """The provider's text per image page of the scan, from or into its cassette."""
    async with client(settings, mode, cassette_path(provider, case)) as llm:
        return await ocr_provider(provider, llm).transcribe(
            scan_pages(case.scan), correlation_id=case.name
        )


async def ocr_embedded_image(settings: Settings, mode: LlmReplayMode) -> OcrResult:
    """Hosted OCR on the TEST page with a picture, sent as a PDF."""
    data = EMBEDDED_IMAGE_PDF.read_bytes()
    async with client(settings, mode, EMBEDDED_IMAGE_CASSETTE) as llm:
        return await llm.ocr(Alias.OCR, PdfDocument(data), CallContext(*HOSTED_OCR_CONTEXT))


def embedded_image_page() -> bytes:
    """A TEST page with a heading, a paragraph and a drawn picture between them."""
    picture = Image.new("RGB", (640, 400), (135, 190, 235))
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, 300, 640, 400), fill=(90, 150, 70))
    draw.ellipse((480, 40, 580, 140), fill=(250, 210, 60))
    draw.rectangle((180, 170, 400, 320), fill=(200, 80, 60))
    draw.polygon([(160, 175), (290, 80), (420, 175)], fill=(110, 60, 50))
    draw.rectangle((260, 240, 310, 320), fill=(90, 60, 40))
    buffer = BytesIO()
    width, height = A4
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    canvas.setFont("Helvetica-Bold", 16)
    canvas.drawString(72, height - 90, "TESTIASIAKIRJA - TEST DOCUMENT")
    canvas.setFont("Helvetica", 11)
    canvas.drawString(72, height - 115, "Kuva asunnosta vuokrailmoitusta varten. Kaikki tiedot")
    canvas.drawString(72, height - 130, "ovat keksittyjä. All data is fictional.")
    canvas.drawImage(ImageReader(picture), 72, height - 470, width=width - 144, height=300)
    canvas.drawString(72, height - 500, "Kuvateksti: omakotitalo kesällä (TEST).")
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-ocr", description="Record OCR cassettes on the golden scans (task 3.7)."
    )
    parser.add_argument("--provider", action="append", choices=PROVIDERS)
    parser.add_argument(
        "--document", action="append", help="golden document id (repeatable); default: all"
    )
    parser.add_argument(
        "--missing", action="store_true", help="only scans without a cassette for the provider"
    )
    return parser


def _write_page_hashes(hashes: dict[str, list[str]]) -> None:
    PAGES_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = PAGES_FILE.with_name(PAGES_FILE.name + ".tmp")
    text = json.dumps(dict(sorted(hashes.items())), indent=2) + "\n"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, PAGES_FILE)


async def _record(
    settings: Settings, providers: Sequence[IntakeOcr], cases: Sequence[ScanCase], missing: bool
) -> None:
    hashes = read_page_hashes()
    for case in cases:
        hashes[case.scan] = page_hashes(scan_pages(case.scan))
    _write_page_hashes(hashes)
    for provider in providers:
        for case in cases:
            if missing and cassette_path(provider, case).exists():
                continue
            texts = await transcribe(settings, "record", provider, case)
            recall = word_recall(twin_text(case), "\n".join(texts))
            print(
                f"{provider:7} {case.name:45} pages {len(texts)}  recall {recall:.3f}", flush=True
            )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-ocr: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    providers: tuple[IntakeOcr, ...] = tuple(args.provider or PROVIDERS)
    cases = [c for c in scan_cases() if args.document is None or c.document_id in args.document]
    if args.document is not None and not cases:
        print("record-ocr: no golden document with that id", file=sys.stderr)
        return 2
    skip_embedded = args.missing and EMBEDDED_IMAGE_CASSETTE.exists()
    if "hosted" in providers and args.document is None and not skip_embedded:
        if not EMBEDDED_IMAGE_PDF.exists():
            EMBEDDED_IMAGE_PDF.write_bytes(embedded_image_page())
        result = asyncio.run(ocr_embedded_image(settings, "record"))
        print(f"hosted  embedded-image pages {len(result.pages)}", flush=True)
    asyncio.run(_record(settings, providers, cases, args.missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
