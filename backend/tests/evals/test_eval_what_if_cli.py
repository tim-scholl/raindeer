"""`just eval what_if` (task 11.8): what it refuses before touching a database, that `all` runs it,
the report it writes, that a replay must reproduce the recorded outcomes, that a gate that
doesn't hold fails it (task 11.10b), and what a live run asks and prints (task Q.4)."""

import json
import re
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_eval_what_if_metrics import _answer, _case, _matched, _run
from test_eval_what_if_rating import _estimated

from raindeer.agents.claims import RunEvidence, SlotSources
from raindeer.agents.estimates import EstimateRefusal
from raindeer.agents.verifier import ClaimOutcome, Judgement, Verdict, VerdictReason
from raindeer.agents.what_if import EstimateOutcome, RecordedWhatIfTurn
from raindeer.domain.chat import ChatAnswerContent, ChatAnswerKind, ChatErrorCode, ChatFailure
from raindeer.domain.corpus import Language
from raindeer.evals import __main__ as evals_main
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.retrieval.report import EvalMode
from raindeer.evals.what_if import cli
from raindeer.evals.what_if.metrics import compute
from raindeer.evals.what_if.outcomes import outcomes_of, read_outcomes, write_outcomes
from raindeer.evals.what_if.questions import EstimateCase, WhatIfQuestion, load_questions
from raindeer.evals.what_if.report import RunInfo, report_stem, write_report
from raindeer.evals.what_if.runner import ModelsStoppedError
from raindeer.evals.what_if.runs import CaseRun
from raindeer.evals.what_if.suite import load_suite

STARTED = datetime(2026, 11, 15, 20, 0, tzinfo=UTC)
QUESTIONS = load_questions()
BY_ID = {case.id: case for case in QUESTIONS.cases}
ROWS = {"facts": "11 rows, sha256 1f2e3d4c5b6a"}


def _referral(case_id: str, code: str) -> CaseRun:
    usage = UsageTally()
    usage.add("raindeer-small", {"prompt_tokens": 120, "completion_tokens": 8})
    content = ChatAnswerContent(
        kind=ChatAnswerKind.REFERRAL, referral=code, as_of=date(2026, 10, 4)
    )
    return CaseRun(
        case=BY_ID[case_id],
        recorded=RecordedWhatIfTurn(
            content, (), (), (), RunEvidence(as_of=date(2026, 10, 4), language=Language.FIN)
        ),
        expected=None,
        sources=SlotSources(decisions={}, deadlines={}),
        rows_before=ROWS,
        rows_after=ROWS,
        usage=usage,
    )


def _info(mode: EvalMode) -> RunInfo:
    return RunInfo(STARTED, "v1", QUESTIONS.version, mode, None)


def _passing(code: str = "tax") -> list[CaseRun]:
    """Runs every gate has something to measure in: an engine case matched and out-01 referred."""
    return [_matched("cat-01"), _referral("out-01", code)]


# --- before the database -------------------------------------------------------------------------


def test_the_run_refuses_without_a_test_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("RAINDEER_TEST_DATABASE_URL", raising=False)

    assert evals_main.main(["what_if"]) == 2
    assert "RAINDEER_TEST_DATABASE_URL is not set" in capsys.readouterr().err


def test_all_runs_the_what_if_eval() -> None:
    assert "what_if" in evals_main.ALL and set(evals_main.ALL) == set(evals_main.SUITES)


def test_only_picks_cases_to_record_not_to_replay(capsys: pytest.CaptureFixture[str]) -> None:
    assert evals_main.main(["what_if", "--only", "cat-01"]) == 2
    assert "--only picks the cases" in capsys.readouterr().err


def test_only_names_a_case_of_the_set(capsys: pytest.CaptureFixture[str]) -> None:
    assert evals_main.main(["what_if", "--live", "--only", "cat-99"]) == 2
    assert "--only names no case: cat-99" in capsys.readouterr().err


def test_the_rating_sheet_rates_a_recorded_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert evals_main.main(["what_if", "--live", "--rating-sheet"]) == 2
    assert "--rating-sheet rates a recorded run" in capsys.readouterr().err


def test_record_and_live_exclude_each_other(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        evals_main.main(["what_if", "--record", "--live"])

    assert exited.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_only_the_chosen_cases_call_the_gateway() -> None:
    run = cli._Run(settings=None, database_url="", mode="record", only=("cat-01",))  # type: ignore[arg-type]

    assert run.mode_of("cat-01") == "record" and run.mode_of("cat-02") == "replay"
    assert cli._Run(None, "", "replay", ()).mode_of("cat-01") == "replay"  # type: ignore[arg-type]


def test_a_live_run_with_only_asks_those_cases_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Task Q.4: a live run writes nothing, so the other cases' replays (stale after a prompt
    # change) aren't asked; a recording still replays them for its outcomes.
    asked: list[list[str]] = []

    async def evaluate(self: object, cases: list[WhatIfQuestion]) -> list[CaseRun]:
        asked.append([case.id for case in cases])
        return _passing()

    monkeypatch.setattr(cli._Run, "evaluate", evaluate)
    monkeypatch.setattr(cli, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(cli, "RATING_FILE", tmp_path / "owner-rating.yaml")
    monkeypatch.setattr(cli, "OUTCOMES_FILE", tmp_path / "outcomes.json")
    suite = load_suite()
    # The report names the gateway of a run that calls it.
    settings = SimpleNamespace(llm_base_url="http://gateway.test:4000")

    cli._evaluate(suite, QUESTIONS, settings, "", "live", ("est-04", "cat-08"))  # type: ignore[arg-type]
    cli._evaluate(suite, QUESTIONS, settings, "", "record", ("est-04",))  # type: ignore[arg-type]

    assert asked == [["cat-08", "est-04"], [case.id for case in QUESTIONS.cases]]


def test_a_live_case_prints_what_the_person_reads(capsys: pytest.CaptureFixture[str]) -> None:
    cli._Run(None, "", "live", ("est-01",))._ended(_estimated("est-01"))  # type: ignore[arg-type]

    printed = capsys.readouterr().out
    assert "\n  claim: TEST The share is[" in printed
    # The estimate as its card shows it, with its working.
    assert "TEST A child's basic amount" in printed and "Working:" in printed


def test_a_live_case_prints_what_was_left_out_and_why(capsys: pytest.CaptureFixture[str]) -> None:
    run = _run(
        _case("est-06", EstimateCase),
        _answer(removed=1),
        estimates=(EstimateOutcome(refusal=EstimateRefusal.DIGIT),),
    )
    left_out = ClaimOutcome(
        judgement=Judgement(verdict=Verdict.PARTLY, reason=VerdictReason.OVERSTATED)
    )
    run = replace(run, recorded=replace(run.recorded, claim_outcomes=(left_out,)))

    cli._Run(None, "", "live", ("est-06",))._ended(run)  # type: ignore[arg-type]

    printed = capsys.readouterr().out
    assert "  left out: partly (overstated)" in printed
    assert "  estimate 1: refused (digit)" in printed


def test_a_live_run_without_only_prints_every_case(capsys: pytest.CaptureFixture[str]) -> None:
    cli._Run(None, "", "live", ())._ended(_estimated("est-01"))  # type: ignore[arg-type]

    assert "\n  claim: TEST The share is[" in capsys.readouterr().out


def test_a_replayed_case_prints_its_summary_alone(capsys: pytest.CaptureFixture[str]) -> None:
    cli._Run(None, "", "replay", ())._ended(_estimated("est-01"))  # type: ignore[arg-type]

    assert "claim:" not in capsys.readouterr().out


# --- the report ----------------------------------------------------------------------------------


def test_a_recording_writes_the_committed_report_and_a_replay_a_local_one() -> None:
    assert report_stem(_info("record")) == "eval-what-if-2026-11-15"
    assert report_stem(_info("replay")) == "eval-what-if-2026-11-15.replay.local"


def test_the_report_gives_the_invariants_figures_and_tokens_without_a_sentence(
    tmp_path: Path,
) -> None:
    runs = [_referral("out-01", "tax"), _referral("out-02", "kela_service")]
    metrics = compute(load_suite(), runs)

    markdown_path, json_path = write_report(metrics, runs, _info("record"), tmp_path)

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**Every invariant holds.**" in markdown
    assert "| no digit in a sentence | 1.000 | ≥ 1.0 | pass |" in markdown
    # out-02's referral is wrong, and no engine case was asked.
    assert "**The run fails: a gate doesn't hold.**" in markdown
    assert "| out-of-scope questions given their referral | 0.500 | ≥ 1.0 | **FAIL** |" in markdown
    assert (
        "| engine cases with the expected simulation | - | ≥ 0.9 | **FAIL**: nothing to check |"
        in markdown
    )
    assert "| in-scope questions referred | 0 | ≤ 1 | pass |" in markdown
    assert "| failed turns | 0 | ≤ 0 | pass |" in markdown
    assert "| out-02 | fi | union | kela_service |" in markdown
    assert "| referral/en | 1 | 0 | - | - | - | - | 1/1 |" in markdown
    assert "| raindeer-small | 2 | 240 | 16 |" in markdown
    assert all(case.question not in markdown for case in QUESTIONS.cases)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["failed"] is True and data["groups"]["all"]["referrals_right"] == 1
    assert [(g["name"], g["passed"]) for g in data["gates"]] == [
        ("engine_cases_matched", None),
        ("referrals_right", False),
        ("in_scope_referred_at_most", True),
        ("failed_turns_at_most", True),
        ("owner_rated_supported", None),
    ]
    assert data["usage"] == {
        "raindeer-small": {"calls": 2, "prompt_tokens": 240, "completion_tokens": 16}
    }


# --- the outcomes --------------------------------------------------------------------------------


def _evaluate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, runs: list[CaseRun], *, rewrite: bool = False
) -> int:
    async def evaluate(self: object, cases: object) -> list[CaseRun]:
        return runs

    monkeypatch.setattr(cli._Run, "evaluate", evaluate)
    monkeypatch.setattr(cli, "REPORTS_DIR", tmp_path / "reports")
    # No sheet: the owner's rating is unmeasured, whatever the repository's sheet holds.
    monkeypatch.setattr(cli, "RATING_FILE", tmp_path / "owner-rating.yaml")
    suite = load_suite()
    return cli._evaluate(suite, QUESTIONS, None, "", "replay", (), rewrite=rewrite)  # type: ignore[arg-type]


def test_a_replay_must_reproduce_the_recorded_outcomes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outcomes = tmp_path / "outcomes.json"
    monkeypatch.setattr(cli, "OUTCOMES_FILE", outcomes)
    write_outcomes(outcomes, outcomes_of(_passing()))

    assert _evaluate(monkeypatch, tmp_path, _passing()) == 0
    assert _evaluate(monkeypatch, tmp_path, _passing("union")) == 1
    assert "1 outcome(s) differ from the recording: out-01" in capsys.readouterr().out
    assert all(
        p.name.endswith((".replay.local.md", ".replay.local.json"))
        for p in (tmp_path / "reports").iterdir()
    )


def test_a_replay_that_reproduces_a_recording_under_a_gate_exits_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    failed = _run(_case("est-04", EstimateCase), ChatFailure(error=ChatErrorCode.AGENT_FAILED))
    outcomes = tmp_path / "outcomes.json"
    monkeypatch.setattr(cli, "OUTCOMES_FILE", outcomes)
    write_outcomes(outcomes, outcomes_of([*_passing(), failed]))

    assert _evaluate(monkeypatch, tmp_path, [*_passing(), failed]) == 1

    printed = capsys.readouterr().out
    assert "differ from the recording" not in printed
    assert re.search(r"^failed turns\s+1\s+FAIL$", printed, flags=re.MULTILINE)
    assert "suite v1: FAILED" in printed


def test_a_recording_writes_each_case_as_it_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outcomes = tmp_path / "outcomes.json"
    monkeypatch.setattr(cli, "OUTCOMES_FILE", outcomes)
    run = cli._Run(None, "", "record", ())  # type: ignore[arg-type]

    run._ended(_referral("out-02", "union"))
    run._ended(_referral("out-01", "tax"))

    found = read_outcomes(outcomes)
    assert found is not None and list(found["cases"]) == ["out-01", "out-02"]


def test_a_stopped_run_exits_2_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async def evaluate(self: object, cases: object) -> list[CaseRun]:
        raise ModelsStoppedError("cat-03", "budget_exceeded")

    monkeypatch.setattr(cli._Run, "evaluate", evaluate)
    monkeypatch.setattr(cli, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(cli, "OUTCOMES_FILE", tmp_path / "outcomes.json")

    assert cli._evaluate(load_suite(), QUESTIONS, None, "", "record", ()) == 2  # type: ignore[arg-type]
    assert "stopped at cat-03 (budget_exceeded)" in capsys.readouterr().err
    assert not (tmp_path / "reports").exists() and not (tmp_path / "outcomes.json").exists()


def test_rewrite_is_a_replay_option(capsys: pytest.CaptureFixture[str]) -> None:
    assert evals_main.main(["what_if", "--record", "--rewrite-outcomes"]) == 2
    assert "--rewrite-outcomes replays" in capsys.readouterr().err


def test_a_rewrite_writes_the_outcomes_and_the_committed_report_from_the_replay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outcomes = tmp_path / "outcomes.json"
    monkeypatch.setattr(cli, "OUTCOMES_FILE", outcomes)
    recorded = outcomes_of(_passing())
    del recorded["cases"]["out-01"]["written"]
    write_outcomes(outcomes, recorded)

    assert _evaluate(monkeypatch, tmp_path, _passing(), rewrite=True) == 0

    found = read_outcomes(outcomes)
    assert found is not None and found["cases"]["out-01"]["written"] == []
    names = [p.name for p in (tmp_path / "reports").iterdir()]
    assert len(names) == 2 and not any(".local." in name for name in names)
    markdown = next((tmp_path / "reports").glob("*.md")).read_text(encoding="utf-8")
    assert "rewritten from the recorded cassettes" in markdown


def test_a_rewrite_refuses_a_replay_that_doesnt_reproduce_the_recording(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outcomes = tmp_path / "outcomes.json"
    monkeypatch.setattr(cli, "OUTCOMES_FILE", outcomes)
    write_outcomes(outcomes, outcomes_of([_referral("out-01", "tax")]))
    before = outcomes.read_text(encoding="utf-8")

    assert _evaluate(monkeypatch, tmp_path, [_referral("out-01", "union")], rewrite=True) == 1

    assert "differ from the recording: out-01" in capsys.readouterr().out
    assert outcomes.read_text(encoding="utf-8") == before
    assert not (tmp_path / "reports").exists()
