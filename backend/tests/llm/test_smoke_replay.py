"""Every smoke case replays from its cassette with no network and reproduces the outcome it
had when recorded (`outcomes.json`), fails and errors included (task 2.7, ADR-0013).

Until task 2.8 records the live cassettes, `evals/fixtures/llm/smoke/` holds placeholders
written from the fake gateway in `smoke_fake_gateway.py` (see the README there).
"""

import json
from pathlib import Path

import pytest

from raindeer.config import get_settings
from raindeer.llm.aliases import Alias
from raindeer.llm.replay import CassetteMissError
from raindeer.llm.smoke.cli import (
    CASSETTES_DIR,
    client_factory,
    main,
    outcome_key,
    read_outcomes,
    rerecord_hint,
    write_outcomes,
)
from raindeer.llm.smoke.runner import CaseResult, Outcome, run_case
from raindeer.llm.smoke.suite import Check, Level, load_suite
from raindeer.llm.tracing import ModelTracer

SUITE = load_suite()
RECORDED = read_outcomes(CASSETTES_DIR)
KEY_SENTINEL = "sk-SENTINEL-smoke-key-4b1e"

CASES: list[tuple[Alias, Check, Level]] = [
    (alias, check, level)
    for alias, entry in SUITE.aliases.items()
    for check, level in entry.cases()
]


@pytest.fixture(autouse=True)
def _gateway_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    # The conftest already sets replay mode; the client still needs a URL and a key to start.
    # The suite never touches the database, but Settings requires its URL.
    monkeypatch.setenv("RAINDEER_DATABASE_URL", "postgresql://unused@localhost/unused")
    monkeypatch.setenv("RAINDEER_LLM_BASE_URL", "http://gateway.test")
    monkeypatch.setenv("RAINDEER_LLM_API_KEY", KEY_SENTINEL)
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("alias", "check", "level"), CASES, ids=[f"{a.name.lower()}-{c.value}" for a, c, _ in CASES]
)
async def test_smoke_case_replays_its_recorded_outcome(
    alias: Alias, check: Check, level: Level
) -> None:
    factory = client_factory(get_settings(), "replay", CASSETTES_DIR, tracer=ModelTracer.disabled())
    result = await run_case(SUITE, SUITE.aliases[alias], check, level, factory)
    assert result.outcome == RECORDED[outcome_key(alias, check)], result.reason


def test_every_case_has_a_cassette_and_a_recorded_outcome_and_nothing_is_left_over() -> None:
    expected = {CASSETTES_DIR / a.name.lower() / f"{c.value}.json" for a, c, _ in CASES}
    assert set(CASSETTES_DIR.glob("*/*.json")) == expected
    assert set(RECORDED) == {outcome_key(a, c) for a, c, _ in CASES}


def _expected_exit_code(aliases: set[Alias] | None = None) -> int:
    """What the CLI must return when it replays the recorded outcomes of these aliases."""
    return int(
        any(
            level == "required" and RECORDED[outcome_key(a, c)] in ("fail", "error")
            for a, c, level in CASES
            if aliases is None or a in aliases
        )
    )


def _result(alias: Alias, check: Check, outcome: Outcome) -> CaseResult:
    return CaseResult(
        alias=alias,
        check=check,
        level="required",
        outcome=outcome,
        reason="r",
        latency_seconds=0.0,
        attempts=1,
        retries=0,
        error_class=None,
        model=None,
        output=None,
    )


def test_recording_some_aliases_keeps_the_other_recorded_outcomes(tmp_path: Path) -> None:
    write_outcomes(
        tmp_path,
        [
            _result(Alias.EXTRACT, Check.JSON_SCHEMA, "pass"),
            _result(Alias.SMALL, Check.LONG_CONTEXT, "fail"),
        ],
    )
    path = write_outcomes(tmp_path, [_result(Alias.SMALL, Check.LONG_CONTEXT, "error")])
    assert read_outcomes(tmp_path) == {"extract/json_schema": "pass", "small/long_context": "error"}
    first = path.read_bytes()
    write_outcomes(tmp_path, [_result(Alias.SMALL, Check.LONG_CONTEXT, "error")])
    assert path.read_bytes() == first


def test_no_recorded_outcomes_reads_as_empty(tmp_path: Path) -> None:
    assert read_outcomes(tmp_path) == {}


def test_no_cassette_holds_the_api_key_or_an_auth_header() -> None:
    # The placeholders were recorded with an `sk-` key (smoke_fake_gateway.py), like LiteLLM's.
    for path in CASSETTES_DIR.rglob("*.json"):
        text = path.read_text(encoding="utf-8").lower()
        assert "authorization" not in text, path
        assert "sk-" not in text, path


def test_rerecord_hint_names_the_alias() -> None:
    assert rerecord_hint(Alias.VISION) == "just smoke-models --record --alias vision"


async def test_a_missing_cassette_fails_its_case_with_the_rerecord_hint(tmp_path: Path) -> None:
    factory = client_factory(get_settings(), "replay", tmp_path, tracer=ModelTracer.disabled())
    with pytest.raises(
        CassetteMissError, match="just smoke-models --record --alias embed"
    ) as raised:
        await run_case(
            SUITE, SUITE.aliases[Alias.EMBED], Check.EMBED_DIMENSION, "required", factory
        )
    assert str(tmp_path / "embed" / "embed_dimension.json") in str(raised.value)


def test_cli_replays_the_whole_suite_and_writes_a_report_without_the_key(tmp_path: Path) -> None:
    assert main(["--report-dir", str(tmp_path)]) == _expected_exit_code()
    reports = sorted(p.name for p in tmp_path.iterdir())
    assert len(reports) == 2
    assert reports[0].startswith("smoke-models-") and reports[0].endswith(".json")
    for path in tmp_path.iterdir():
        assert KEY_SENTINEL not in path.read_text(encoding="utf-8")
    data = json.loads((tmp_path / reports[0]).read_text(encoding="utf-8"))
    assert data["mode"] == "replay"
    assert data["gateway"] == "gateway.test"
    assert data["summary"]["required_not_passed"] == sum(
        level == "required" and RECORDED[outcome_key(a, c)] in ("fail", "error")
        for a, c, level in CASES
    )
    replayed = {
        f"{r['alias'].removeprefix('raindeer-')}/{r['check']}": r["outcome"]
        for r in data["results"]
        if r["check"]
    }
    assert replayed == RECORDED


def test_cli_limits_the_run_to_the_given_aliases(tmp_path: Path) -> None:
    code = main(["--alias", "embed", "--alias", "rerank", "--report-dir", str(tmp_path)])
    assert code == _expected_exit_code({Alias.EMBED})
    (report,) = [p for p in tmp_path.iterdir() if p.suffix == ".json"]
    assert report.name.endswith("-embed-rerank.json")
    data = json.loads(report.read_text(encoding="utf-8"))
    assert {r["alias"] for r in data["results"]} == {"raindeer-embed", "raindeer-rerank"}


def test_cli_refuses_an_unknown_alias(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["--alias", "nonsense", "--report-dir", str(tmp_path)])
    assert raised.value.code == 2
    assert "nonsense" in capsys.readouterr().err


def test_cli_without_a_gateway_url_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("RAINDEER_LLM_BASE_URL")
    get_settings.cache_clear()
    assert main(["--report-dir", str(tmp_path)]) == 2
    assert "RAINDEER_LLM_BASE_URL" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
