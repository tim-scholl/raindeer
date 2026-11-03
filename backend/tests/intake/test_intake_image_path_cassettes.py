"""Classification and extraction on the golden scans, on each image path, from the cassettes that
`just record-image-path` wrote (task 3.9). The OCR text replays from task 3.7's cassettes.

Each scan must classify right from each OCR provider's text and reach a valid payload, or a typed
failure, on each path. The measured accuracy and the comparison of the paths are 3.14's. The
identifier check over the text requests is in test_intake_text_path_cassettes.py.
"""

import json

import pytest

from raindeer.config import IntakeOcr, Settings
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.evals.extraction.scoring import classification_matches, field_outcomes
from raindeer.evals.image_path import (
    IMAGE_PATHS,
    STAGES,
    ImagePath,
    cassette_path,
    classify_path,
    run_classify,
    run_extract,
    scan_pdf_cases,
)
from raindeer.evals.ocr import PROVIDERS
from raindeer.evals.text_path import (
    CASSETTES_DIR,
    PdfCase,
    format_classification,
    format_extraction,
)
from raindeer.intake.ocr import TranscriptionCutOffError
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.errors import ModelRequestError, StructuredOutputError

CASES = scan_pdf_cases()
EXTRACTED = [case for case in CASES if case.extracted]
# Where intake stops with a typed failure instead of a payload; the job maps each to a reason.
TYPED_FAILURES = (StructuredOutputError, ModelRequestError, TranscriptionCutOffError)
# Path and scan of each recorded typed failure, so a change either way shows up here.
# Direct vision of the five-page register scans: the hosted vision provider answers 413, payload
# too large (ADR-0022 amendments 2026-10-30 and 2026-11-03).
EXPECTED_FAILURES: dict[tuple[ImagePath, str], type[Exception]] = {
    ("vision", "iida-incomes-register.scan"): ModelRequestError,
    ("vision", "iida-incomes-register.restyled.scan"): ModelRequestError,
}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        # As recorded, whatever the environment says: another set would redact differently.
        llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
        # The golden documents are synthetic: their page images may be sent.
        synthetic_data_only=True,
    )


def test_the_set_has_every_scan() -> None:
    assert len(CASES) == 32
    assert len(EXTRACTED) == 24
    assert sum(case.pdf.endswith(".restyled.scan.pdf") for case in CASES) == 4


def test_every_scan_has_its_cassettes_and_no_others() -> None:
    # The vision path classifies the hosted OCR text: no classification cassettes of its own.
    expected = {
        cassette_path("classify", classify_path(provider), case)
        for provider in PROVIDERS
        for case in CASES
    }
    expected |= {cassette_path("extract", path, case) for path in IMAGE_PATHS for case in EXTRACTED}
    present = {
        path
        for stage in STAGES
        for image_path in IMAGE_PATHS
        for path in (CASSETTES_DIR / f"{stage}_{image_path}").glob("*.json")
    }

    assert sorted(map(str, expected - present)) == []
    assert sorted(map(str, present - expected)) == []


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_every_scan_is_classified_as_its_type_from_its_ocr_text(
    provider: IntakeOcr, case: PdfCase, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    result = await run_classify(settings, "replay", provider, case)

    with capsys.disabled():
        print(f"\n{provider:7} " + format_classification(case, result, 0.0))
    assert classification_matches(case.golden, result)


@pytest.mark.parametrize("path", IMAGE_PATHS)
@pytest.mark.parametrize("case", EXTRACTED, ids=lambda case: case.name)
async def test_every_scan_gives_a_valid_payload_or_a_typed_failure(
    path: ImagePath, case: PdfCase, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    expected_failure = EXPECTED_FAILURES.get((path, case.name))
    try:
        extraction = await run_extract(settings, "replay", path, case)
    except TYPED_FAILURES as error:
        with capsys.disabled():
            print(f"\n{path:10} {case.name:42} {type(error).__name__}")
        assert type(error) is expected_failure
        return

    assert expected_failure is None
    assert case.golden.type is not None
    assert isinstance(extraction.payload, EXTRACTION_MODELS[case.golden.type])
    # Shown without -s: the field results per scan and path (3.14 turns them into accuracy).
    with capsys.disabled():
        print(
            "\n"
            + "\n".join(f"{path:10} {line}" for line in format_extraction(case, extraction, 0.0))
        )
    assert field_outcomes(
        case.golden, extraction.payload.model_dump(mode="json"), extraction.issues
    )


@pytest.mark.parametrize("case", EXTRACTED, ids=lambda case: case.name)
def test_vision_requests_are_kept_as_their_hash_only(case: PdfCase) -> None:
    """The vision requests can't be searched for identifiers: their page images make them too
    large to store. What they hold is pinned instead: the cassette answers a request only when
    its body hash matches (the extraction test above), `extract_vision` sends only the prompt and
    the page images, and the vision prompts take no placeholders (test_intake_extract.py). The
    identifiers in the page images go to the local vision alias only (ADR-0017)."""
    cassette = json.loads(cassette_path("extract", "vision", case).read_text(encoding="utf-8"))

    # One request per scan: the answer validated the first time, and recording starts empty.
    assert len(cassette["interactions"]) == 1
    for interaction in cassette["interactions"]:
        assert interaction["path"] == "/v1/chat/completions"
        assert "body" not in interaction
        assert "body_sha256" in interaction
