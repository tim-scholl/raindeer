"""The extraction eval replays its recorded run (task 3.14, the 2.7 decision).

`just eval extraction --record` wrote the cassettes and `outcomes.json`; replaying every golden
rendering on every path must give the same outcomes: each classification's answer, each
extraction's typed failure and the result of every field that wasn't ok. A difference means the
code that scores or calls the models changed what the recording measured.
"""

import pytest

from raindeer.config import Settings
from raindeer.evals.extraction.outcomes import outcomes_of, read_outcomes
from raindeer.evals.extraction.runner import Cassettes, renderings, run_eval
from raindeer.evals.image_path import cassette_path as image_cassette_path
from raindeer.evals.image_path import scan_pdf_cases
from raindeer.evals.ocr import PROVIDERS, scan_cases
from raindeer.evals.ocr import cassette_path as ocr_cassette_path
from raindeer.evals.text_path import cassette_path as text_cassette_path
from raindeer.evals.text_path import pdf_cases
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        # As recorded, whatever the environment says: another would redact differently.
        llm_external_aliases=RECORDED_EXTERNAL_ALIASES,
    )


def test_the_eval_reads_the_recorders_cassettes() -> None:
    cassettes = Cassettes()
    for case in pdf_cases():
        assert cassettes.classify("text_layer", case) == text_cassette_path("classify", case)
        assert cassettes.extract("text_layer", case) == text_cassette_path("extract", case)
    for case in scan_pdf_cases():
        for source in ("ocr_hosted", "ocr_vision"):
            assert cassettes.classify(source, case) == image_cassette_path("classify", source, case)
            assert cassettes.extract(source, case) == image_cassette_path("extract", source, case)
        for path in ("vision_hosted", "vision_vision"):
            assert cassettes.extract(path, case) == image_cassette_path("extract", "vision", case)
    for scan in scan_cases():
        case = next(c for c in scan_pdf_cases() if c.pdf == scan.scan)
        for provider in PROVIDERS:
            assert cassettes.ocr(provider, case) == ocr_cassette_path(provider, scan)


async def test_a_replay_reproduces_the_recorded_outcomes(settings: Settings) -> None:
    recorded = read_outcomes(Cassettes().outcomes_file)
    assert recorded, "no outcomes.json: just eval extraction --record (the owner's machine)"

    records = await run_eval(settings, "replay", renderings())
    replayed = outcomes_of([*records.classifications, *records.extractions])

    assert sorted(replayed.keys() ^ recorded.keys()) == []
    differing = {
        key: (recorded[key], replayed[key]) for key in replayed if recorded[key] != replayed[key]
    }
    assert differing == {}
