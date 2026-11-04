"""Every golden rendering through intake's stages, per path, with no database (task 3.14).

Renderings: the born-digital PDFs (text layer) and the scans, both designs of the register
extracts. A scan's image pages go to each OCR provider; each provider's text is classified, and
the extracted types are extracted on each image path:
- `ocr_hosted`, `ocr_vision`: text extraction from that provider's OCR text;
- `vision_hosted`, `vision_vision`: direct vision on the page images, grounded on that provider's
  OCR text. The vision request holds no OCR text, so both replay one answer: `vision_vision`
  always reads the `extract_vision` cassette that `vision_hosted` wrote or replays.

Extraction uses the golden type, as the recorders do, so a field result never depends on the
classifier's answer. A scan's pages are all image pages (task 3.7), so the stages are called as
`intake.paths` would call them, on page images rendered once per process (`evals.ocr.scan_pages`,
shared with the OCR tests): the requests are the same bytes.

The cassettes are those of `just record-ocr`, `record-text-path` and `record-image-path` (same
layout under `Cassettes.root`). A typed failure, the kind the intake job maps to
`extraction_failed`, is a result of its record, not an error of the run; anything else (a
cassette miss, the gateway down after the client's retries) stops the run.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal, get_args

from raindeer.config import IntakeImagePath, IntakeOcr, LlmReplayMode, Settings
from raindeer.domain.kinds import ParsePath
from raindeer.evals.extraction.scoring import FieldOutcome, classification_matches, field_outcomes
from raindeer.evals.image_path import scan_pdf_cases
from raindeer.evals.ocr import scan_pages
from raindeer.evals.text_path import CASSETTES_DIR, PdfCase, page_texts, pdf_cases
from raindeer.intake.classify import Classification, classify
from raindeer.intake.extract import TextExtraction, extract, extract_vision
from raindeer.intake.ocr import ocr_provider
from raindeer.intake.paths import OCR_PARSE_PATHS
from raindeer.intake.pipeline import EXTRACTION_FAILURES
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import BUDGET_EXCEEDED, ModelRequestError
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

# Where a model reads the document from: the text layer or one OCR provider's text.
TextSource = Literal["text_layer", "ocr_hosted", "ocr_vision"]
TEXT_SOURCES: Final[tuple[TextSource, ...]] = get_args(TextSource)
# How a rendering is extracted: the text layer (PDFs), or one of the image paths (scans).
EvalPath = Literal["text_layer", "ocr_hosted", "ocr_vision", "vision_hosted", "vision_vision"]
EVAL_PATHS: Final[tuple[EvalPath, ...]] = get_args(EvalPath)
SCAN_PATHS: Final[tuple[EvalPath, ...]] = EVAL_PATHS[1:]
RERECORD_HINT: Final = "just eval extraction --record (the owner's machine, gateway up)"

_SCAN_PATH_SETTINGS: Final[dict[EvalPath, tuple[IntakeOcr, IntakeImagePath]]] = {
    "ocr_hosted": ("hosted", "ocr"),
    "ocr_vision": ("vision", "ocr"),
    "vision_hosted": ("hosted", "vision"),
    "vision_vision": ("vision", "vision"),
}


def path_settings(path: EvalPath) -> tuple[IntakeOcr, IntakeImagePath]:
    """`RAINDEER_INTAKE_OCR` and `RAINDEER_INTAKE_IMAGE_PATH` of a scan path."""
    return _SCAN_PATH_SETTINGS[path]


def scan_path(ocr: IntakeOcr, image_path: IntakeImagePath) -> EvalPath:
    return next(path for path, pair in _SCAN_PATH_SETTINGS.items() if pair == (ocr, image_path))


def default_scan_path() -> EvalPath:
    """The image path intake takes unless configured otherwise: the settings' code defaults,
    not the environment, so the gates don't follow a local `.env`."""
    fields = Settings.model_fields
    ocr: IntakeOcr = fields["intake_ocr"].default
    image_path: IntakeImagePath = fields["intake_image_path"].default
    return scan_path(ocr, image_path)


def source_of(provider: IntakeOcr) -> TextSource:
    return "ocr_hosted" if provider == "hosted" else "ocr_vision"


def is_scan(case: PdfCase) -> bool:
    return case.pdf.endswith(".scan.pdf")


def design(case: PdfCase) -> Literal["plain", "restyled"]:
    """The register extracts' second design (task 3.3d) is `restyled`; everything else `plain`."""
    return "restyled" if ".restyled." in case.pdf else "plain"


def renderings() -> list[PdfCase]:
    """Every golden PDF, then every golden scan, each sorted by file name."""
    return pdf_cases() + scan_pdf_cases()


@dataclass(frozen=True)
class Cassettes:
    """The cassette layout of the intake recorders, under `root`."""

    root: Path = CASSETTES_DIR

    @property
    def outcomes_file(self) -> Path:
        return self.root / "outcomes.json"

    def ocr(self, provider: IntakeOcr, case: PdfCase) -> Path:
        return self.root / "ocr" / provider / f"{case.name}.json"

    def classify(self, source: TextSource, case: PdfCase) -> Path:
        directory = "classify" if source == "text_layer" else f"classify_{source}"
        return self.root / directory / f"{case.name}.json"

    def extract(self, path: EvalPath, case: PdfCase) -> Path:
        if path == "text_layer":
            directory = "extract"
        elif path.startswith("vision_"):
            directory = "extract_vision"
        else:
            directory = f"extract_{path}"
        return self.root / directory / f"{case.name}.json"


# --- Records -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class TextRecord:
    """The text a model reads: the text layer, or OCR text (None when OCR failed)."""

    case: PdfCase
    source: TextSource
    pages: tuple[str, ...] | None = field(repr=False)
    error: str | None
    seconds: float


@dataclass(frozen=True)
class ClassificationRecord:
    case: PdfCase
    source: TextSource
    # None when the call ended in a typed failure (`error`).
    result: Classification | None
    error: str | None
    seconds: float

    @property
    def correct(self) -> bool:
        return classification_matches(self.case.golden, self.result)


@dataclass(frozen=True)
class ExtractionRecord:
    case: PdfCase
    path: EvalPath
    outcomes: tuple[FieldOutcome, ...]
    # The typed failure that ended the extraction (or the OCR it needed); then nothing proposed.
    error: str | None
    # The model call's time; `vision_vision` repeats `vision_hosted`'s, whose answer it reuses.
    seconds: float
    # `extract_<type>/v1`, or `extract_<type>_vision/v1`; None when no answer came back.
    prompt: str | None


@dataclass
class Records:
    texts: list[TextRecord] = field(default_factory=list)
    classifications: list[ClassificationRecord] = field(default_factory=list)
    extractions: list[ExtractionRecord] = field(default_factory=list)


Record = TextRecord | ClassificationRecord | ExtractionRecord
OnRecord = Callable[[Record], None]


# --- Running -----------------------------------------------------------------------------------


def _client(settings: Settings, mode: LlmReplayMode, cassette: Path) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def _stop_on_spent_budget(error: Exception) -> None:
    """A spent gateway budget isn't the case's failure: it stops the run, as an unavailable model
    does, instead of reporting every case failed (task 7.4b)."""
    if isinstance(error, ModelRequestError) and error.reason == BUDGET_EXCEEDED:
        raise error


@dataclass
class _Runner:
    settings: Settings
    # `replay` reads the cassettes, `record` calls the gateway and writes them.
    mode: Literal["replay", "record"]
    cassettes: Cassettes
    paths: tuple[EvalPath, ...]
    on_record: OnRecord | None
    records: Records = field(default_factory=Records)

    def _add(self, record: Record) -> None:
        if isinstance(record, TextRecord):
            self.records.texts.append(record)
        elif isinstance(record, ClassificationRecord):
            self.records.classifications.append(record)
        else:
            self.records.extractions.append(record)
        if self.on_record is not None:
            self.on_record(record)

    async def pdf(self, case: PdfCase) -> None:
        pages = page_texts(case.pdf)
        self._add(TextRecord(case, "text_layer", pages, None, 0.0))
        await self._classify(case, "text_layer", pages)
        if not case.extracted:
            return
        golden_type = case.golden.type
        assert golden_type is not None  # extracted documents have a type
        cassette = self.cassettes.extract("text_layer", case)
        started = time.perf_counter()
        try:
            async with _client(self.settings, self.mode, cassette) as llm:
                extraction = await extract(
                    llm,
                    golden_type,
                    pages,
                    ParsePath.TEXT_LAYER,
                    received_on=case.golden.received,
                    correlation_id=case.name,
                )
        except EXTRACTION_FAILURES as error:
            _stop_on_spent_budget(error)
            self._add(self._failed(case, "text_layer", type(error).__name__, started))
            return
        self._add(self._extracted(case, "text_layer", extraction, time.perf_counter() - started))

    async def scan(self, case: PdfCase) -> None:
        # Rendered before any timer starts. The stages get the image pages, where `intake.paths`
        # would send every page to vision: the same only while every page is an image page.
        if len(scan_pages(case.pdf)) != len(page_texts(case.pdf)):
            raise ValueError(f"{case.name} has a page with a text layer")
        providers = [
            p for p in OCR_PARSE_PATHS if any(path_settings(x)[0] == p for x in self.paths)
        ]
        texts: dict[IntakeOcr, TextRecord] = {}
        for provider in providers:
            texts[provider] = await self._ocr(case, provider)
            pages = texts[provider].pages
            if pages is None:
                self._add(
                    ClassificationRecord(
                        case, source_of(provider), None, texts[provider].error, 0.0
                    )
                )
            else:
                await self._classify(case, source_of(provider), pages)
        if not case.extracted:
            return
        vision_seconds = 0.0
        for path in self.paths:
            provider, image_path = path_settings(path)
            text = texts[provider]
            if text.pages is None:
                outcomes = tuple(field_outcomes(case.golden, None, ()))
                self._add(ExtractionRecord(case, path, outcomes, text.error, 0.0, None))
                continue
            record = await self._extract_scan(case, path, text.pages, provider, image_path)
            if path == "vision_hosted":
                vision_seconds = record.seconds
            elif path == "vision_vision":
                record = ExtractionRecord(
                    case, path, record.outcomes, record.error, vision_seconds, record.prompt
                )
            self._add(record)

    async def _ocr(self, case: PdfCase, provider: IntakeOcr) -> TextRecord:
        started = time.perf_counter()
        try:
            async with _client(self.settings, self.mode, self.cassettes.ocr(provider, case)) as llm:
                texts = await ocr_provider(provider, llm).transcribe(
                    scan_pages(case.pdf), correlation_id=case.name
                )
        except EXTRACTION_FAILURES as error:
            _stop_on_spent_budget(error)
            seconds = time.perf_counter() - started
            record = TextRecord(case, source_of(provider), None, type(error).__name__, seconds)
        else:
            seconds = time.perf_counter() - started
            record = TextRecord(case, source_of(provider), tuple(texts), None, seconds)
        self._add(record)
        return record

    async def _classify(self, case: PdfCase, source: TextSource, pages: Sequence[str]) -> None:
        started = time.perf_counter()
        try:
            async with _client(
                self.settings, self.mode, self.cassettes.classify(source, case)
            ) as llm:
                result = await classify(llm, pages, correlation_id=case.name)
        except EXTRACTION_FAILURES as error:
            _stop_on_spent_budget(error)
            seconds = time.perf_counter() - started
            self._add(ClassificationRecord(case, source, None, type(error).__name__, seconds))
            return
        self._add(ClassificationRecord(case, source, result, None, time.perf_counter() - started))

    async def _extract_scan(
        self,
        case: PdfCase,
        path: EvalPath,
        pages: tuple[str, ...],
        provider: IntakeOcr,
        image_path: IntakeImagePath,
    ) -> ExtractionRecord:
        golden_type = case.golden.type
        assert golden_type is not None  # extracted documents have a type
        # `vision_vision` grounds `vision_hosted`'s answer on the other OCR text.
        mode: LlmReplayMode = "replay" if path == "vision_vision" else self.mode
        started = time.perf_counter()
        try:
            async with _client(self.settings, mode, self.cassettes.extract(path, case)) as llm:
                if image_path == "vision":
                    extraction = await extract_vision(
                        llm,
                        golden_type,
                        scan_pages(case.pdf),
                        pages,
                        received_on=case.golden.received,
                        correlation_id=case.name,
                    )
                else:
                    extraction = await extract(
                        llm,
                        golden_type,
                        pages,
                        OCR_PARSE_PATHS[provider],
                        received_on=case.golden.received,
                        correlation_id=case.name,
                    )
        except EXTRACTION_FAILURES as error:
            _stop_on_spent_budget(error)
            return self._failed(case, path, type(error).__name__, started)
        return self._extracted(case, path, extraction, time.perf_counter() - started)

    def _extracted(
        self, case: PdfCase, path: EvalPath, extraction: TextExtraction, seconds: float
    ) -> ExtractionRecord:
        payload = extraction.payload.model_dump(mode="json")
        outcomes = tuple(field_outcomes(case.golden, payload, extraction.issues))
        prompt = f"{extraction.prompt_name}/{extraction.prompt_version}"
        return ExtractionRecord(case, path, outcomes, None, seconds, prompt)

    def _failed(
        self, case: PdfCase, path: EvalPath, error: str, started: float
    ) -> ExtractionRecord:
        outcomes = tuple(field_outcomes(case.golden, None, ()))
        return ExtractionRecord(case, path, outcomes, error, time.perf_counter() - started, None)


async def run_eval(
    settings: Settings,
    mode: Literal["replay", "record"],
    cases: Sequence[PdfCase],
    paths: Sequence[EvalPath] = EVAL_PATHS,
    *,
    cassettes: Cassettes | None = None,
    on_record: OnRecord | None = None,
) -> Records:
    """Run `cases` on `paths`, one call at a time (the local models serve one request at once).
    PDFs run when `text_layer` is among the paths, scans when an image path is."""
    ordered = tuple(path for path in EVAL_PATHS if path in paths)
    scan_paths = tuple(path for path in ordered if path != "text_layer")
    runner = _Runner(settings, mode, cassettes or Cassettes(), scan_paths, on_record)
    for case in cases:
        if not is_scan(case):
            if "text_layer" in ordered:
                await runner.pdf(case)
        elif scan_paths:
            await runner.scan(case)
    return runner.records
