"""`just eval retrieval` (task 5.13a): what it refuses before touching a database, and the report
it writes."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.domain.corpus import Language
from raindeer.evals.__main__ import main as eval_main
from raindeer.evals.retrieval import cli
from raindeer.evals.retrieval.cli import QUERY_CASSETTE
from raindeer.evals.retrieval.outcomes import outcomes_of, read_outcomes, write_outcomes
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
    assert QUERY_CASSETTE.parts[-4:] == ("fixtures", "llm", "retrieval", "queries.json.gz")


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
        labels={hit: "938/2014 § 35"},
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
    # Only the miss is listed, with its accepted section's rank at each stage.
    assert "| fi-02 | 938/2014 § 35 | - | - | - | - |" in markdown
    assert "| fi-01 | 938/2014 § 35 |" not in markdown
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["failed"] is True
    assert report["questions"][0]["ranks"] == {stage.value: 1 for stage in Stage}
    assert report["questions"][1]["accepted"] == {
        "938/2014 § 35": {stage.value: None for stage in Stage}
    }
    assert report["stages"]["fin"]["reranked"]["recall"] == {"1": 0.5, "5": 0.5, "10": 0.5}


def test_only_a_recording_run_writes_the_committed_report_name() -> None:
    started = datetime(2026, 10, 29, 23, 30, tzinfo=UTC)
    info = RunInfo(started, "v1", "TEST", "record", "gateway:4000")

    # Dated in Helsinki: 23.30 UTC is already the next day there.
    assert report_stem(info) == "eval-retrieval-2026-10-30"
    live = RunInfo(started, "v1", "TEST", "live", "gateway:4000")
    assert report_stem(live) == "eval-retrieval-2026-10-30.live.local"


def test_a_run_without_misses_says_so(tmp_path: Path) -> None:
    runs = [run("fi-01", 5)]
    info = RunInfo(datetime(2026, 10, 29, 10, tzinfo=UTC), "v1", "TEST", "replay", None)

    markdown_path, _ = write_report(compute(runs, 0.9), runs, info, tmp_path)

    assert "Every question has an accepted wording in the reranked top 5." in (
        markdown_path.read_text(encoding="utf-8")
    )


class FakeRun:
    """Stands in for the database and the gateway: `_run` answers these runs."""

    def __init__(self, runs: list[QuestionRun]) -> None:
        self.runs = runs

    async def __call__(self, *args: object) -> list[QuestionRun]:
        return self.runs


@pytest.fixture
def no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/x_test")
    monkeypatch.setattr(cli, "_migrate", lambda url: None)
    monkeypatch.setattr(
        cli,
        "_settings",
        lambda mode, url: Settings(
            database_url=SecretStr(url),
            llm_base_url="http://gateway.test:4000",
            llm_api_key=SecretStr("TEST-not-a-key"),
        ),
    )


def eval_run(cassette: Path, report_dir: Path, *flags: str) -> int:
    return eval_main(
        ["retrieval", *flags, "--cassette", str(cassette), "--report-dir", str(report_dir)]
    )


@pytest.mark.usefixtures("no_database")
def test_a_recording_writes_the_outcomes_next_to_the_cassette(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = [run("fi-01", 1)]
    monkeypatch.setattr(cli, "_run", FakeRun(runs))

    assert eval_run(tmp_path / "queries.json", tmp_path, "--record") == 0

    assert read_outcomes(tmp_path / "outcomes.json") == outcomes_of(runs)


@pytest.mark.usefixtures("no_database")
def test_a_live_run_leaves_the_outcomes_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "_run", FakeRun([run("fi-01", 1)]))

    assert eval_run(tmp_path / "queries.json", tmp_path, "--live") == 0

    assert not (tmp_path / "outcomes.json").exists()


@pytest.mark.usefixtures("no_database")
def test_a_replay_reproducing_the_recording_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_outcomes(tmp_path / "outcomes.json", outcomes_of([run("fi-01", 1)]))
    cassette = tmp_path / "queries.json"
    cassette.write_text("{}", encoding="utf-8")
    # Other ids, same ranks: the outcomes hold ranks and labels, never ids.
    monkeypatch.setattr(cli, "_run", FakeRun([run("fi-01", 1)]))

    assert eval_run(cassette, tmp_path) == 0


@pytest.mark.usefixtures("no_database")
def test_a_replay_differing_from_the_recording_fails_and_names_the_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_outcomes(tmp_path / "outcomes.json", outcomes_of([run("fi-01", 1), run("fi-02", 2)]))
    cassette = tmp_path / "queries.json"
    cassette.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "_run", FakeRun([run("fi-01", 1), run("fi-02", 3)]))

    assert eval_run(cassette, tmp_path) == 1

    assert "1 question(s) differ from the recording: fi-02" in capsys.readouterr().err


@pytest.mark.usefixtures("no_database")
def test_a_replay_before_any_recorded_outcomes_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cassette = tmp_path / "queries.json"
    cassette.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "_run", FakeRun([run("fi-01", 1)]))

    assert eval_run(cassette, tmp_path) == 0

    assert "no recorded outcomes yet" in capsys.readouterr().out


@pytest.mark.usefixtures("no_database")
def test_a_replay_with_unreadable_outcomes_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "outcomes.json").write_text('{"format": 99}', encoding="utf-8")
    cassette = tmp_path / "queries.json"
    cassette.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "_run", FakeRun([run("fi-01", 1)]))

    assert eval_run(cassette, tmp_path) == 2

    assert "outcomes.json: unreadable (" in capsys.readouterr().err
