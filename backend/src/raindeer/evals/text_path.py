"""Classification and text-path extraction on the golden PDFs (task 3.8): cassettes and results.

`just record-text-path` classifies every born-digital golden PDF (both designs of the register
extracts) and extracts the ones intake extracts, against the live gateway, writing one cassette
per stage and PDF under evals/fixtures/llm/intake/{classify,extract}/. `--live` runs the same
calls without writing cassettes, for prompt iteration. Extraction always uses the golden type,
so an extraction cassette doesn't depend on the classifier's answer.

pytest replays the cassettes (tests/intake/test_intake_text_path_cassettes.py). Only born-digital
PDFs: their text layer is the same on every platform, unlike their rendered pixels (task 3.7).
"""

import argparse
import asyncio
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal, get_args

from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.domain.extraction.common import FieldKind
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, REPO_DIR
from raindeer.intake.catalog import FieldSpec, document_specs
from raindeer.intake.classify import Classification, classify
from raindeer.intake.extract import TextExtraction, extract
from raindeer.intake.parsing import parse
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "intake"
Stage = Literal["classify", "extract"]
STAGES: Final[tuple[Stage, ...]] = get_args(Stage)
RERECORD_HINT: Final = "just record-text-path (the owner's machine, gateway up)"


@dataclass(frozen=True)
class PdfCase:
    """A born-digital golden PDF and its golden document."""

    pdf: str
    golden: GoldenDocument

    @property
    def name(self) -> str:
        return self.pdf.removesuffix(".pdf")

    @property
    def extracted(self) -> bool:
        return self.golden.expected_failure is None


def pdf_cases() -> list[PdfCase]:
    """Every born-digital golden PDF, the second design's included, sorted by file name."""
    cases = []
    for golden in load_golden(GOLDEN_DIR).values():
        cases.append(PdfCase(golden.renderings.pdf, golden))
        if golden.renderings.restyled is not None:
            cases.append(PdfCase(golden.renderings.restyled, golden))
    return sorted(cases, key=lambda case: case.pdf)


@cache
def page_texts(pdf: str) -> tuple[str, ...]:
    data = (FIXTURES_DIR / pdf).read_bytes()
    return tuple(page.text for page in parse(data, "application/pdf").pages)


def cassette_path(stage: Stage, case: PdfCase) -> Path:
    return CASSETTES_DIR / stage / f"{case.name}.json"


def client(settings: Settings, mode: LlmReplayMode, cassette: Path | None) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


async def run_classify(settings: Settings, mode: LlmReplayMode, case: PdfCase) -> Classification:
    cassette = None if mode == "live" else cassette_path("classify", case)
    async with client(settings, mode, cassette) as llm:
        return await classify(llm, page_texts(case.pdf), correlation_id=case.name)


async def run_extract(settings: Settings, mode: LlmReplayMode, case: PdfCase) -> TextExtraction:
    if case.golden.type is None or not case.extracted:
        raise ValueError(f"{case.name} is not extracted")
    cassette = None if mode == "live" else cassette_path("extract", case)
    async with client(settings, mode, cassette) as llm:
        return await extract(
            llm,
            case.golden.type,
            page_texts(case.pdf),
            ParsePath.TEXT_LAYER,
            received_on=case.golden.received,
            correlation_id=case.name,
        )


# --- Results -----------------------------------------------------------------------------------


def classification_matches(case: PdfCase, result: Classification) -> bool:
    """Type, draft flag and failure reason as the golden document has them."""
    return (
        result.document_type == case.golden.type
        and result.draft == case.golden.draft
        and result.failure == case.golden.expected_failure
    )


class FieldResult(StrEnum):
    OK = "ok"
    # Marked `needs_review` by validation: not proposed, the review asks for it.
    REVIEW = "review"
    # Proposed with a value other than the golden one: what the phase must never do.
    WRONG = "wrong"


@dataclass(frozen=True)
class FieldOutcome:
    path: str
    result: FieldResult
    critical: bool
    expected: object
    got: object


def field_outcomes(case: PdfCase, extraction: TextExtraction) -> list[FieldOutcome]:
    """Every leaf value of the golden extraction and of the answer, by indexed path."""
    if case.golden.type is None or case.golden.extraction is None:
        raise ValueError(f"{case.name} has no golden extraction")
    spec = document_specs()[case.golden.type]
    expected: dict[str, object] = {}
    got: dict[str, object] = {}
    _leaves(spec.fields, case.golden.extraction, "", expected)
    _leaves(spec.fields, extraction.payload.model_dump(mode="json"), "", got)
    review = {issue.field for issue in extraction.issues}
    outcomes = []
    for path in sorted(expected.keys() | got.keys() | review):
        want, have = expected.get(path), got.get(path)
        if path in review:
            result = FieldResult.REVIEW
        elif want == have:
            result = FieldResult.OK
        else:
            result = FieldResult.WRONG
        outcomes.append(FieldOutcome(path, result, _critical(spec.fields, path), want, have))
    return outcomes


def _leaves(
    fields: Sequence[FieldSpec], data: dict[str, Any], prefix: str, out: dict[str, object]
) -> None:
    for field_spec in fields:
        path = prefix + field_spec.name
        value = data.get(field_spec.name)
        if field_spec.type is FieldKind.OBJECT and field_spec.fields is not None:
            _leaves(field_spec.fields, value or {}, f"{path}.", out)
        elif field_spec.type is FieldKind.LIST and field_spec.fields is not None:
            for index, item in enumerate(value or []):
                _leaves(field_spec.fields, item, f"{path}[{index}].", out)
        else:
            out[path] = value


def _critical(fields: Sequence[FieldSpec], path: str) -> bool:
    """The `critical` flag of the field at an indexed path (`periods[1].amount`)."""
    current: FieldSpec | None = None
    level: Sequence[FieldSpec] = fields
    for step in path.split("."):
        name = step.split("[", 1)[0]
        current = next(f for f in level if f.name == name)
        level = current.fields or ()
    return current is not None and current.critical


def format_classification(case: PdfCase, result: Classification, seconds: float) -> str:
    verdict = "ok  " if classification_matches(case, result) else "FAIL"
    expected = f"{case.golden.type or 'other'}{' draft' if case.golden.draft else ''}"
    got = f"{result.document_type or 'other'}{' draft' if result.draft else ''}"
    failure = result.failure.value if result.failure else "-"
    return f"{verdict} {case.name:42} want {expected:30} got {got:30} {failure:18} {seconds:5.1f}s"


def format_extraction(case: PdfCase, extraction: TextExtraction, seconds: float) -> list[str]:
    outcomes = field_outcomes(case, extraction)
    counts = {result: sum(o.result is result for o in outcomes) for result in FieldResult}
    lines = [
        f"{case.name:42} ok {counts[FieldResult.OK]:3}  review {counts[FieldResult.REVIEW]:3}"
        f"  wrong {counts[FieldResult.WRONG]:3}  {seconds:5.1f}s"
    ]
    reasons: dict[str, list[str]] = {}
    for issue in extraction.issues:
        reasons.setdefault(issue.field, []).append(issue.reason)
    for outcome in outcomes:
        if outcome.result is FieldResult.OK:
            continue
        mark = "!" if outcome.critical else " "
        detail = f"({', '.join(reasons[outcome.path])})" if outcome.path in reasons else ""
        lines.append(
            f"   {mark} {outcome.result.value:6} {outcome.path:32} {detail:15} "
            f"want {outcome.expected!r} got {outcome.got!r}"
        )
    return lines


# --- Command line ------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-text-path",
        description="Classify and extract the golden PDFs against the live gateway (task 3.8).",
    )
    parser.add_argument("--stage", action="append", choices=STAGES)
    parser.add_argument(
        "--document", action="append", help="golden document id (repeatable); default: all"
    )
    types = [t.value for t in DocumentType if t is not DocumentType.UNCLASSIFIED] + ["other"]
    parser.add_argument("--type", action="append", choices=types)
    parser.add_argument(
        "--missing", action="store_true", help="only PDFs without a cassette for the stage"
    )
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


def _selected(args: argparse.Namespace) -> list[PdfCase]:
    cases = pdf_cases()
    if args.document is not None:
        cases = [case for case in cases if case.golden.id in args.document]
    if args.type is not None:
        cases = [case for case in cases if (case.golden.type or "other") in args.type]
    return cases


async def _run(
    settings: Settings, stages: Sequence[Stage], cases: Sequence[PdfCase], args: argparse.Namespace
) -> int:
    mode: LlmReplayMode = "live" if args.live else "record"
    failures = 0
    for stage in stages:
        for case in cases:
            if stage == "extract" and not case.extracted:
                continue
            if args.missing and cassette_path(stage, case).exists():
                continue
            started = time.perf_counter()
            if stage == "classify":
                result = await run_classify(settings, mode, case)
                failures += not classification_matches(case, result)
                print(format_classification(case, result, time.perf_counter() - started))
            else:
                extraction = await run_extract(settings, mode, case)
                lines = format_extraction(case, extraction, time.perf_counter() - started)
                print("\n".join(lines), flush=True)
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-text-path: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    cases = _selected(args)
    if not cases:
        print("record-text-path: no golden PDF matches", file=sys.stderr)
        return 2
    stages: tuple[Stage, ...] = tuple(args.stage or STAGES)
    failures = asyncio.run(_run(settings, stages, cases, args))
    if failures:
        print(f"classification: {failures} wrong", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
