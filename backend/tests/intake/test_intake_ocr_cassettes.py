"""Parsing and OCR on the golden set, from the cassettes `just record-ocr` wrote (task 3.7).

That every golden value is in a PDF's text layer is tested in tests/evals, through
`page_texts`, which reads the text layer with intake's parser.
"""

import json
from collections.abc import Iterator
from typing import Any

import pytest

from raindeer.config import IntakeOcr, Settings
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR
from raindeer.evals.ocr import (
    CASSETTES_DIR,
    EMBEDDED_IMAGE_CASSETTE,
    PROVIDERS,
    ScanCase,
    cassette_path,
    ocr_embedded_image,
    page_hashes,
    read_page_hashes,
    scan_cases,
    scan_pages,
    transcribe,
    twin_text,
    word_recall,
)
from raindeer.intake.parsing import parse
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES

CASES = scan_cases()


def _born_digital() -> list[str]:
    names = []
    for golden in load_golden(GOLDEN_DIR).values():
        names.append(golden.renderings.pdf)
        if golden.renderings.restyled is not None:
            names.append(golden.renderings.restyled)
    return sorted(names)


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


def test_the_set_has_both_designs_of_the_scans() -> None:
    assert len(CASES) == 32
    assert sum(case.scan.endswith(".restyled.scan.pdf") for case in CASES) == 4


@pytest.mark.parametrize("name", _born_digital())
def test_every_golden_pdf_page_has_a_text_layer(name: str) -> None:
    document = parse((FIXTURES_DIR / name).read_bytes(), "application/pdf")

    assert document.image_pages == ()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_every_scan_page_is_an_image_page(case: ScanCase) -> None:
    document = parse((FIXTURES_DIR / case.scan).read_bytes(), "application/pdf")

    assert document.image_pages == tuple(range(len(document.pages)))


def test_scan_pages_render_as_on_the_recording_machine() -> None:
    recorded = read_page_hashes()
    different = [
        case.scan for case in CASES if page_hashes(scan_pages(case.scan)) != recorded.get(case.scan)
    ]
    assert not different, (
        "these scans render to other PNG bytes than when the OCR cassettes were recorded, so "
        f"their requests won't match (pypdfium2, Pillow or zlib changed?): {different}"
    )


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_the_provider_returns_text_for_every_scan(
    provider: IntakeOcr, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = []
    empty = []
    for case in CASES:
        texts = await transcribe(settings, "replay", provider, case)
        assert len(texts) == len(scan_pages(case.scan))
        empty += [f"{case.name} page {index}" for index, text in enumerate(texts) if not text]
        rows.append((case.name, len(texts), word_recall(twin_text(case), "\n".join(texts))))
    # Shown without -s: word recall per scan is this task's measure; 3.14 measures accuracy.
    with capsys.disabled():
        print(f"\nWord recall per scan, {provider} OCR, against the born-digital text layer:")
        for name, pages, recall in rows:
            print(f"  {name:45} pages {pages}  recall {recall:.3f}")
        mean = sum(recall for *_, recall in rows) / len(rows)
        print(f"  mean {mean:.3f}")
    assert not empty


def test_every_scan_has_a_cassette_per_provider() -> None:
    missing = [
        str(cassette_path(provider, case).relative_to(CASSETTES_DIR))
        for provider in PROVIDERS
        for case in CASES
        if not cassette_path(provider, case).exists()
    ]
    assert not missing


def _image_base64_values(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "image_base64":
                yield item
            yield from _image_base64_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _image_base64_values(item)


def test_no_ocr_cassette_holds_embedded_images() -> None:
    cassettes = sorted(CASSETTES_DIR.glob("**/*.json"))
    assert len(cassettes) > len(CASES)
    for path in cassettes:
        if path.name == "pages.json":
            continue
        values = list(_image_base64_values(json.loads(path.read_text(encoding="utf-8"))))
        assert all(value is None for value in values), path.name


def test_the_embedded_image_page_shows_the_flag_is_forwarded() -> None:
    """Mistral found the picture, and the answer still holds no image data."""
    cassette = json.loads(EMBEDDED_IMAGE_CASSETTE.read_text(encoding="utf-8"))
    (interaction,) = cassette["interactions"]
    (response,) = interaction["responses"]
    images = [image for page in response["json"]["pages"] for image in page["images"]]
    assert images
    assert all(image.get("image_base64") is None for image in images)


async def test_the_embedded_image_page_replays(settings: Settings) -> None:
    result = await ocr_embedded_image(settings, "replay")

    assert "TEST" in result.pages[0].markdown


def test_word_recall_counts_repeated_words() -> None:
    assert word_recall("Palkka 100 palkka", "PALKKA 100") == pytest.approx(2 / 3)
    assert word_recall("", "anything") == 1.0
    assert word_recall("a b", "") == 0.0
