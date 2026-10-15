"""Classification and extraction on the golden scans, on each image path (task 3.9).

`just record-image-path` runs every golden scan (both designs of the register extracts) through
`intake.paths` against the live gateway and writes one cassette per stage, path and scan under
evals/fixtures/llm/intake/:
- `classify_ocr_hosted/`, `classify_ocr_vision/`: classification of each OCR provider's text;
- `extract_ocr_hosted/`, `extract_ocr_vision/`: text extraction from that text;
- `extract_vision/`: direct vision extraction from the page images, grounded on the hosted OCR
  text (the default provider). The vision request holds no OCR text, so one cassette serves any.

The OCR text itself always replays from the cassettes of task 3.7 (`evals.ocr`). `--live` runs
the calls without writing cassettes, for prompt iteration. Extraction always uses the golden
type, so an extraction cassette doesn't depend on the classifier's answer.

pytest replays the cassettes (tests/intake/test_intake_image_path_cassettes.py). Scans only:
their page images are the same bytes on every platform, unlike born-digital pages (task 3.7).
"""

import argparse
import asyncio
import sys
import time
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Final, Literal, get_args

from raindeer.config import IntakeImagePath, IntakeOcr, LlmReplayMode, Settings, get_settings
from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR
from raindeer.evals.extraction.scoring import classification_matches
from raindeer.evals.ocr import CASSETTES_DIR as OCR_CASSETTES_DIR
from raindeer.evals.ocr import PROVIDERS, scan_cases
from raindeer.evals.text_path import (
    CASSETTES_DIR,
    PdfCase,
    format_classification,
    format_extraction,
)
from raindeer.intake.classify import Classification, classify
from raindeer.intake.extract import TextExtraction
from raindeer.intake.ocr import ocr_provider
from raindeer.intake.parsing import ParsedDocument, parse
from raindeer.intake.paths import DocumentText, extract_document, read_text
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

# The three ways an image document can be extracted (ADR-0015): OCR text from either provider,
# or the page images.
ImagePath = Literal["ocr_hosted", "ocr_vision", "vision"]
IMAGE_PATHS: Final[tuple[ImagePath, ...]] = get_args(ImagePath)
Stage = Literal["classify", "extract"]
STAGES: Final[tuple[Stage, ...]] = get_args(Stage)
# The OCR text the vision path is grounded on, and classified from, in these cassettes.
VISION_GROUNDING_OCR: Final[IntakeOcr] = "hosted"
RERECORD_HINT: Final = "just record-image-path (the owner's machine, gateway up)"


def scan_pdf_cases() -> list[PdfCase]:
    """Every golden scan as a case of `evals.text_path`, sorted by file name."""
    golden = load_golden(GOLDEN_DIR)
    return [PdfCase(case.scan, golden[case.document_id]) for case in scan_cases()]


def path_settings(path: ImagePath) -> tuple[IntakeOcr, IntakeImagePath]:
    """The `RAINDEER_INTAKE_OCR` and `RAINDEER_INTAKE_IMAGE_PATH` values of a path."""
    if path == "vision":
        return VISION_GROUNDING_OCR, "vision"
    return ("hosted" if path == "ocr_hosted" else "vision"), "ocr"


def classify_path(provider: IntakeOcr) -> ImagePath:
    return "ocr_hosted" if provider == "hosted" else "ocr_vision"


def cassette_path(stage: Stage, path: ImagePath, case: PdfCase) -> Path:
    return CASSETTES_DIR / f"{stage}_{path}" / f"{case.name}.json"


def client(settings: Settings, mode: LlmReplayMode, cassette: Path | None) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


@cache
def _parsed(scan: str) -> tuple[bytes, ParsedDocument]:
    data = (FIXTURES_DIR / scan).read_bytes()
    return data, parse(data, "application/pdf")


async def ocr_text(settings: Settings, provider: IntakeOcr, case: PdfCase) -> DocumentText:
    """The scan's text from the OCR cassettes of task 3.7."""
    data, document = _parsed(case.pdf)
    # Named after the scan, as `evals.ocr.cassette_path` names them.
    cassette = OCR_CASSETTES_DIR / provider / f"{case.name}.json"
    async with client(settings, "replay", cassette) as llm:
        return await read_text(
            data, document, ocr_provider(provider, llm), correlation_id=case.name
        )


async def run_classify(
    settings: Settings, mode: LlmReplayMode, provider: IntakeOcr, case: PdfCase
) -> Classification:
    text = await ocr_text(settings, provider, case)
    cassette = None if mode == "live" else cassette_path("classify", classify_path(provider), case)
    async with client(settings, mode, cassette) as llm:
        return await classify(llm, text.pages, correlation_id=case.name)


async def run_extract(
    settings: Settings, mode: LlmReplayMode, path: ImagePath, case: PdfCase
) -> TextExtraction:
    if case.golden.type is None or not case.extracted:
        raise ValueError(f"{case.name} is not extracted")
    provider, image_path = path_settings(path)
    text = await ocr_text(settings, provider, case)
    data, document = _parsed(case.pdf)
    cassette = None if mode == "live" else cassette_path("extract", path, case)
    async with client(settings, mode, cassette) as llm:
        return await extract_document(
            llm,
            case.golden.type,
            data,
            document,
            text,
            image_path,
            received_on=case.golden.received,
            correlation_id=case.name,
        )


# --- Command line ------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-image-path",
        description="Classify and extract the golden scans on each image path (task 3.9).",
    )
    parser.add_argument("--stage", action="append", choices=STAGES)
    parser.add_argument("--path", action="append", choices=IMAGE_PATHS)
    parser.add_argument(
        "--document", action="append", help="golden document id (repeatable); default: all"
    )
    types = [t.value for t in DocumentType if t is not DocumentType.UNCLASSIFIED] + ["other"]
    parser.add_argument("--type", action="append", choices=types)
    parser.add_argument(
        "--missing", action="store_true", help="only scans without a cassette for the stage"
    )
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


def _selected(args: argparse.Namespace) -> list[PdfCase]:
    cases = scan_pdf_cases()
    if args.document is not None:
        cases = [case for case in cases if case.golden.id in args.document]
    if args.type is not None:
        cases = [case for case in cases if (case.golden.type or "other") in args.type]
    return cases


async def _run(
    settings: Settings,
    stages: Sequence[Stage],
    paths: Sequence[ImagePath],
    cases: Sequence[PdfCase],
    args: argparse.Namespace,
) -> int:
    mode: LlmReplayMode = "live" if args.live else "record"
    failures = 0
    if "classify" in stages:
        # The vision path classifies the grounding OCR's text: no cassettes of its own.
        for provider in (p for p in PROVIDERS if classify_path(p) in paths):
            for case in cases:
                if (
                    args.missing
                    and cassette_path("classify", classify_path(provider), case).exists()
                ):
                    continue
                started = time.perf_counter()
                result = await run_classify(settings, mode, provider, case)
                failures += not classification_matches(case.golden, result)
                line = format_classification(case, result, time.perf_counter() - started)
                print(f"{classify_path(provider):10} {line}", flush=True)
    if "extract" in stages:
        for path in paths:
            for case in cases:
                if not case.extracted:
                    continue
                if args.missing and cassette_path("extract", path, case).exists():
                    continue
                started = time.perf_counter()
                extraction = await run_extract(settings, mode, path, case)
                lines = format_extraction(case, extraction, time.perf_counter() - started)
                print("\n".join(f"{path:10} {line}" for line in lines), flush=True)
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-image-path: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    cases = _selected(args)
    if not cases:
        print("record-image-path: no golden scan matches", file=sys.stderr)
        return 2
    stages: tuple[Stage, ...] = tuple(args.stage or STAGES)
    paths: tuple[ImagePath, ...] = tuple(args.path or IMAGE_PATHS)
    failures = asyncio.run(_run(settings, stages, paths, cases, args))
    if failures:
        print(f"classification: {failures} wrong", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
