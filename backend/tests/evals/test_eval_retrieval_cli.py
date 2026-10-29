"""`just eval retrieval` (task 5.13a): what it refuses before touching a database, and the report
it writes."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from raindeer.domain.corpus import Language
from raindeer.evals.__main__ import main as eval_main
from raindeer.evals.retrieval.cli import QUERY_CASSETTE
from raindeer.evals.retrieval.report import RunInfo, report_stem, write_report
from raindeer.evals.retrieval.scoring import QuestionRun, Stage, compute


def test_a_replay_without_the_cassette_refuses_with_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "queries.json"

    code = eval_main(["retrieval", "--cassette", str(missing), "--report-dir", str(tmp_path)])

    assert code == 2
    error = capsys.readouterr().err
    assert f"no query cassette at {missing}" in error
    assert "just eval retrieval --record" in error
    assert list(tmp_path.iterdir()) == []


def test_the_query_cassette_lives_with_the_other_model_fixtures() -> None:
    assert QUERY_CASSETTE.parts[-4:] == ("fixtures", "llm", "retrieval", "queries.json")


def test_the_run_refuses_a_database_not_named_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cassette = tmp_path / "queries.json"
    cassette.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/raindeer")

    code = eval_main(["retrieval", "--cassette", str(cassette), "--report-dir", str(tmp_path)])

    assert code == 2
    assert "must name a *_test database, not 'raindeer'" in capsys.readouterr().err


def run(question_id: str, rank: int | None, *, reranked: bool = True) -> QuestionRun:
    hit = uuid4()
    order = [uuid4() for _ in range(3)]
    if rank is not None:
        order.insert(rank - 1, hit)
    return QuestionRun(
        question_id=question_id,
        language=Language.FIN,
        accepted=frozenset({hit}),
        stages={stage: tuple(order) for stage in Stage},
        reranked=reranked,
    )


def test_the_report_shows_the_gate_the_stages_and_each_question(tmp_path: Path) -> None:
    runs = [run("fi-01", 1), run("fi-02", None, reranked=False)]
    info = RunInfo(
        started_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
        suite_version="v1",
        questions_version="TEST",
        mode="replay",
        gateway=None,
    )

    markdown_path, json_path = write_report(compute(runs, 0.9), runs, info, tmp_path)

    assert markdown_path.name == "eval-retrieval-2026-10-29.replay.local.md"
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "| recall@5, Finnish, reranked | 0.500 | ≥ 0.9 | **FAIL** |" in markdown
    assert "**Not reranked** (each one fails the run): fi-02." in markdown
    assert "| reranked | 2 | 0.500 | 0.500 | 0.500 | 0.500 |" in markdown
    assert "| fi-02 | - | - | - | - | **no** |" in markdown
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["failed"] is True
    assert report["questions"][0]["ranks"] == {stage.value: 1 for stage in Stage}
    assert report["stages"]["fin"]["reranked"]["recall"] == {"1": 0.5, "5": 0.5, "10": 0.5}


def test_only_a_recording_run_writes_the_committed_report_name() -> None:
    started = datetime(2026, 10, 29, 23, 30, tzinfo=UTC)
    info = RunInfo(started, "v1", "TEST", "record", "gateway:4000")

    # Dated in Helsinki: 23.30 UTC is already the next day there.
    assert report_stem(info) == "eval-retrieval-2026-10-30"
    live = RunInfo(started, "v1", "TEST", "live", "gateway:4000")
    assert report_stem(live) == "eval-retrieval-2026-10-30.live.local"
