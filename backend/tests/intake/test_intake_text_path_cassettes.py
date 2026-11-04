"""Classification and text-path extraction on the golden PDFs, from the cassettes that
`just record-text-path` wrote (task 3.8). The measured accuracy is 3.14's; here every PDF must
classify right and extract to a valid payload, and no request may carry an identifier: that
check covers the image-path cassettes with text requests too (task 3.9).
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from raindeer.config import Settings
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.documents.sources import PiiCategory
from raindeer.evals.extraction.scoring import classification_matches, field_outcomes
from raindeer.evals.text_path import (
    CASSETTES_DIR,
    STAGES,
    PdfCase,
    cassette_path,
    format_classification,
    format_extraction,
    pdf_cases,
    run_classify,
    run_extract,
)
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.security.pii import redact_identifiers

CASES = pdf_cases()
EXTRACTED = [case for case in CASES if case.extracted]
# The identifier categories ADR-0017 always redacts before a model call in intake.
IDENTIFIER_CATEGORIES = (PiiCategory.HETU, PiiCategory.IBAN, PiiCategory.PHONE, PiiCategory.EMAIL)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        # As recorded, whatever the environment says: another set would redact differently.
        llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )


def test_the_set_has_every_born_digital_pdf() -> None:
    assert len(CASES) == 32
    assert len(EXTRACTED) == 24
    assert sum(case.pdf.endswith(".restyled.pdf") for case in CASES) == 4


def test_every_pdf_has_its_cassettes_and_no_others() -> None:
    expected = {cassette_path("classify", case) for case in CASES}
    expected |= {cassette_path("extract", case) for case in EXTRACTED}
    present = {path for stage in STAGES for path in (CASSETTES_DIR / stage).glob("*.json")}

    assert sorted(map(str, expected - present)) == []
    assert sorted(map(str, present - expected)) == []


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_every_golden_pdf_is_classified_as_its_type(
    case: PdfCase, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    result = await run_classify(settings, "replay", case)

    with capsys.disabled():
        print("\n" + format_classification(case, result, 0.0))
    assert classification_matches(case.golden, result)


@pytest.mark.parametrize("case", EXTRACTED, ids=lambda case: case.name)
async def test_every_extracted_pdf_gives_a_valid_payload(
    case: PdfCase, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    extraction = await run_extract(settings, "replay", case)

    assert case.golden.type is not None
    assert isinstance(extraction.payload, EXTRACTION_MODELS[case.golden.type])
    # Shown without -s: the field results per document (3.14 turns them into accuracy).
    with capsys.disabled():
        print("\n" + "\n".join(format_extraction(case, extraction, 0.0)))
    assert field_outcomes(
        case.golden, extraction.payload.model_dump(mode="json"), extraction.issues
    )


# Their requests carry page images and are kept as a hash only (`llm.replay`); what they may hold
# is tested in tests/intake/test_intake_image_path_cassettes.py.
IMAGE_REQUEST_DIRS = frozenset({"ocr", "extract_vision"})


def _cassettes() -> list[Path]:
    """Every cassette of intake whose requests are text only."""
    return sorted(
        path
        for path in CASSETTES_DIR.glob("*/*.json")
        if path.parent.name not in IMAGE_REQUEST_DIRS
    )


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _golden_identifiers() -> set[str]:
    values: set[str] = set()
    for golden in load_golden(GOLDEN_DIR).values():
        for category in IDENTIFIER_CATEGORIES:
            values.update(golden.pii.get(category, ()))
    return values


def _leaks(cassettes: list[Path], identifiers: set[str]) -> list[str]:
    """The cassettes with a request that holds an identifier, or whose body wasn't stored."""
    leaks = []
    for path in cassettes:
        for interaction in json.loads(path.read_text(encoding="utf-8"))["interactions"]:
            # A body over the size limit is kept as its hash only, and can't be checked.
            if "body" not in interaction:
                leaks.append(f"{path.name}: body not stored")
                continue
            for text in _strings(interaction["body"]):
                if any(value in text for value in identifiers) or redact_identifiers(text) != text:
                    leaks.append(path.name)
    return leaks


def test_no_request_holds_an_identifier() -> None:
    cassettes = _cassettes()
    identifiers = _golden_identifiers()
    assert cassettes and identifiers

    assert _leaks(cassettes, identifiers) == []


@pytest.mark.parametrize(
    "body",
    [
        {"messages": [{"role": "user", "content": "Hakija 140392-937D"}]},
        {"messages": [{"role": "user", "content": "Tili FI76 9710 0012 3456 71"}]},
        {"messages": [{"role": "user", "content": "TEST Henkilö, ID-1234"}]},
    ],
)
def test_the_leak_check_finds_an_identifier(tmp_path: Path, body: dict[str, Any]) -> None:
    path = tmp_path / "leak.json"
    interaction = {"hash": "h", "method": "POST", "path": "/v1/chat/completions", "body": body}
    path.write_text(json.dumps({"format": 1, "interactions": [interaction]}), encoding="utf-8")

    assert _leaks([path], {"ID-1234"}) == ["leak.json"]


def test_the_leak_check_refuses_a_body_kept_as_its_hash(tmp_path: Path) -> None:
    path = tmp_path / "hashed.json"
    interaction = {"hash": "h", "method": "POST", "path": "/", "body_sha256": "0" * 64}
    path.write_text(json.dumps({"format": 1, "interactions": [interaction]}), encoding="utf-8")

    assert _leaks([path], set()) == ["hashed.json: body not stored"]
