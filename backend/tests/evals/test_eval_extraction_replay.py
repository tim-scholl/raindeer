"""The extraction eval replays its recorded run (task 3.14, the 2.7 decision).

`just eval extraction --record` wrote the cassettes and `outcomes.json`; replaying every golden
rendering on every path must give the same outcomes: each classification's answer, each
extraction's typed failure and the result of every field that wasn't ok. A difference means the
code that scores or calls the models changed what the recording measured.
"""

import json
from pathlib import Path

import httpx2
import pytest

from raindeer.config import LlmReplayMode, Settings
from raindeer.evals.extraction import runner
from raindeer.evals.extraction.outcomes import outcomes_of, read_outcomes
from raindeer.evals.extraction.runner import Cassettes, renderings, run_eval
from raindeer.evals.image_path import cassette_path as image_cassette_path
from raindeer.evals.image_path import scan_pdf_cases
from raindeer.evals.ocr import PROVIDERS, scan_cases
from raindeer.evals.ocr import cassette_path as ocr_cassette_path
from raindeer.evals.text_path import cassette_path as text_cassette_path
from raindeer.evals.text_path import pdf_cases
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import BUDGET_EXCEEDED, ModelRequestError
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

BUDGET_EXCEEDED_BODY = (
    Path(__file__).parents[1] / "llm" / "fixtures" / "budget_exceeded_response.json"
)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        # As recorded, whatever the environment says: another would redact differently.
        llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
        # The golden documents are synthetic: the vision paths may send their page images.
        synthetic_data_only=True,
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


def _rejecting_gateway(monkeypatch: pytest.MonkeyPatch, status: int, body: object) -> list[str]:
    """Every client the runner builds talks to a gateway that rejects each request."""
    requests: list[str] = []

    def reject(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        return httpx2.Response(status, json=body)

    def client(settings: Settings, mode: LlmReplayMode, cassette: Path) -> LlmClient:
        transport = httpx2.MockTransport(reject)
        return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())

    monkeypatch.setattr(runner, "_client", client)
    return requests


def _one_pdf_and_one_scan() -> list[runner.PdfCase]:
    cases = renderings()
    return [
        next(case for case in cases if not runner.is_scan(case)),
        next(case for case in cases if runner.is_scan(case)),
    ]


@pytest.mark.parametrize("scan", [False, True])
async def test_a_spent_budget_stops_the_run(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, scan: bool
) -> None:
    # Not a failure of the case: a run that went on would report every case failed (task 7.4b).
    requests = _rejecting_gateway(monkeypatch, 429, json.loads(BUDGET_EXCEEDED_BODY.read_text()))
    case = _one_pdf_and_one_scan()[scan]

    with pytest.raises(ModelRequestError) as caught:
        await run_eval(settings, "replay", [case])

    assert caught.value.reason == BUDGET_EXCEEDED
    assert len(requests) == 1


@pytest.mark.parametrize("scan", [False, True])
async def test_a_spent_budget_at_extraction_stops_the_run(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, scan: bool
) -> None:
    # OCR and classification replay their recordings; the budget runs out at extraction.
    body = json.loads(BUDGET_EXCEEDED_BODY.read_text())
    rejected: list[str] = []

    def reject(request: httpx2.Request) -> httpx2.Response:
        rejected.append(request.url.path)
        return httpx2.Response(429, json=body)

    def client(settings: Settings, mode: LlmReplayMode, cassette: Path) -> LlmClient:
        extract = cassette.parent.name.startswith("extract")
        transport = httpx2.MockTransport(reject) if extract else ReplayTransport("replay", cassette)
        return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())

    monkeypatch.setattr(runner, "_client", client)
    case = next(c for c in renderings() if runner.is_scan(c) == scan and c.extracted)

    with pytest.raises(ModelRequestError) as caught:
        await run_eval(settings, "replay", [case])

    assert caught.value.reason == BUDGET_EXCEEDED
    assert len(rejected) == 1


async def test_another_rejected_request_fails_the_cases_and_the_run_goes_on(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rejecting_gateway(monkeypatch, 401, {"error": {"message": "TEST", "type": "auth_error"}})

    records = await run_eval(settings, "replay", _one_pdf_and_one_scan())

    # Every stage that calls a model; a PDF's text layer doesn't.
    failed = [*records.classifications, *records.extractions]
    assert len(records.classifications) == 3  # the PDF, and the scan from each OCR provider
    assert all(record.error == "ModelRequestError" for record in failed)
