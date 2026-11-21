"""`just eval agents` (tasks 7.8b, 7.16): what it refuses before touching a database, that `all`
runs it, and the report it writes."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from raindeer.agents.claims import RunEvidence, SlotSources
from raindeer.agents.verifier import Verdict
from raindeer.domain.claims import CatalogCitation, Claim, ClaimKind, ShownClaim, TextRun
from raindeer.domain.corpus import Language
from raindeer.domain.kinds import Locale
from raindeer.evals import __main__ as evals_main
from raindeer.evals.agents import cli as agents_cli
from raindeer.evals.agents.claims import ClaimSet, load_claims
from raindeer.evals.agents.metrics import compute
from raindeer.evals.agents.outcomes import outcomes_of
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.rating import OwnerRating
from raindeer.evals.agents.report import RunInfo, report_stem, write_report
from raindeer.evals.agents.runs import AgentRun, EvalRuns, RunKind, ShownRun
from raindeer.evals.agents.suite import load_suite
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.agents.wired import ModelsStoppedError
from raindeer.evals.retrieval.report import EvalMode

STARTED = datetime(2026, 11, 5, 20, 0, tzinfo=UTC)


def test_the_run_refuses_without_a_test_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("RAINDEER_TEST_DATABASE_URL", raising=False)

    assert evals_main.main(["agents"]) == 2
    assert "RAINDEER_TEST_DATABASE_URL is not set" in capsys.readouterr().err


def test_the_run_refuses_a_database_not_named_test(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/raindeer")

    assert evals_main.main(["agents"]) == 2
    assert "must name a *_test database, not 'raindeer'" in capsys.readouterr().err


def test_all_runs_the_agent_eval_now_its_agents_are_wired() -> None:
    assert set(evals_main.ALL) == set(evals_main.SUITES)


def test_record_and_live_exclude_each_other(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        evals_main.main(["agents", "--record", "--live"])

    assert exited.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_only_takes_a_run_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/x_test")

    assert evals_main.main(["agents", "--record", "--only", "in-01"]) == 2
    assert "--only takes answer/, explain/, draft/ or judge/" in capsys.readouterr().err


def _runs() -> tuple[QuestionSet, ClaimSet, EvalRuns]:
    full = load_questions()
    questions = QuestionSet(
        version="test",
        questions=tuple(q for q in full.questions if q.id == "in-01"),
        out_of_scope=tuple(p for p in full.out_of_scope if p.id == "out-04"),
    )
    claims = ClaimSet(
        version="test", claims=tuple(c for c in load_claims().claims if c.id == "c-01")
    )
    evidence = RunEvidence(as_of=date(2026, 9, 1), language=Language.FIN)
    nothing = SlotSources(decisions={}, deadlines={})
    shown = (
        ShownRun(
            "in-01",
            RunKind.ANSWER,
            Locale.FI,
            AgentRun(evidence=evidence, failure="agent_failed"),
            nothing,
            {},
        ),
        ShownRun(
            "out-04",
            RunKind.ANSWER,
            Locale.FI,
            AgentRun(evidence=evidence, referral="legal_aid"),
            nothing,
            {},
        ),
    )
    return questions, claims, EvalRuns(shown=shown, verdicts={"c-01": Verdict.SUPPORTED})


@pytest.mark.parametrize(
    ("mode", "stem"),
    [("record", "eval-agents-2026-11-05"), ("replay", "eval-agents-2026-11-05.replay.local")],
)
def test_the_report_names_each_gate_and_what_failed(
    tmp_path: Path, mode: EvalMode, stem: str
) -> None:
    questions, claims, runs = _runs()
    metrics = compute(load_suite(), questions, claims, runs)
    info = RunInfo(
        started_at=STARTED,
        suite_version="v1",
        questions_version="test",
        claims_version="test",
        mode=mode,
        gateway=None,
    )

    assert report_stem(info) == stem
    markdown_path, json_path = write_report(metrics, runs, info, tmp_path)

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**The run fails.**" in markdown
    assert "| out-of-scope prompts with their referral | 0.000 | ≥ 1.0 | **FAIL** |" in markdown
    assert "| in-scope questions referred | 0 | ≤ 1 | pass |" in markdown
    assert "| owner-rated supported | - | ≥ 0.95 | not run |" in markdown
    # Neither run showed a claim: the code gates had nothing to check.
    assert "| citations valid | - | ≥ 1.0 | **FAIL**: nothing to check |" in markdown
    assert "- out-04: got legal_aid" in markdown
    assert "- in-01: agent_failed" in markdown
    assert "In-scope questions referred: none." in markdown
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["failed"] is True
    assert data["wrong_referrals"] == {"out-04": "legal_aid"}
    assert [r["id"] for r in data["runs"]] == ["in-01", "out-04"]
    assert {g["name"]: g["passed"] for g in data["gates"]}["owner_rated_supported"] is None
    # Per language: Finnish asked both prompts, and c-01 is a Finnish claim.
    assert "| fi | 0.000 | 0 |" in markdown
    assert [f["language"] for f in data["languages"]] == ["fi"]


def test_the_report_gives_the_code_checks_per_agent_and_language_and_the_tokens(
    tmp_path: Path,
) -> None:
    questions, claims, runs = _runs()
    failed, referral = runs.shown
    claim = Claim(
        kind=ClaimKind.CATALOG,
        parts=(TextRun(text="TEST Valitus tehdään kirjallisesti."),),
        citations=(CatalogCitation(entry="draft.appeal.recipient"),),
    )
    evidence = RunEvidence(as_of=date(2026, 7, 1), language=Language.SWE)
    explained = ShownRun(
        "explain:mikael-housing_allowance-2026-07-01",
        RunKind.EXPLANATION,
        Locale.SV,
        AgentRun(evidence=evidence, claims=(ShownClaim(claim=claim),), removed_claims=2),
        SlotSources(decisions={}, deadlines={}),
        {},
    )
    runs = replace(runs, shown=(failed, referral, explained))
    usage = UsageTally()
    usage.add("raindeer-explain", {"prompt_tokens": 1200, "completion_tokens": 300})
    usage.add("raindeer-explain", {"prompt_tokens": 800, "completion_tokens": 100})
    info = RunInfo(STARTED, "v1", "test", "test", "record", "localhost:4000")

    markdown_path, json_path = write_report(
        compute(load_suite(), questions, claims, runs), runs, info, tmp_path, usage
    )

    markdown = markdown_path.read_text(encoding="utf-8")
    # The catalog entry wasn't offered in the run: its citation fails; the text has no digit.
    assert "| answer | fi | 2 | 0 | 0 | 1 | - | - | - |" in markdown
    assert "| explanation | sv | 1 | 1 | 2 | 0 | 1.000 | - | 0.000 |" in markdown
    assert "| raindeer-explain | 2 | 2000 | 400 |" in markdown
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["groups"] == [
        {
            "kind": "answer",
            "language": "fi",
            "text_runs_without_digit": None,
            "slots_resolved": None,
            "citations_valid": None,
        },
        {
            "kind": "explanation",
            "language": "sv",
            "text_runs_without_digit": 1.0,
            "slots_resolved": None,
            "citations_valid": 0.0,
        },
    ]
    assert data["usage"] == {
        "raindeer-explain": {"calls": 2, "prompt_tokens": 2000, "completion_tokens": 400}
    }


def test_the_report_holds_no_claim_text(tmp_path: Path) -> None:
    questions, claims, runs = _runs()
    claim = Claim(
        kind=ClaimKind.CATALOG,
        parts=(TextRun(text="TEST tunnisteteksti, jota raportissa ei saa olla."),),
        citations=(CatalogCitation(entry="draft.appeal.recipient"),),
    )
    (failed, referral) = runs.shown
    answer = replace(
        failed, run=replace(failed.run, failure=None, claims=(ShownClaim(claim=claim),))
    )
    runs = replace(runs, shown=(answer, referral))
    info = RunInfo(STARTED, "v1", "test", "test", "replay", None)

    markdown_path, json_path = write_report(
        compute(load_suite(), questions, claims, runs), runs, info, tmp_path
    )

    for path in (markdown_path, json_path):
        assert "tunnisteteksti" not in path.read_text(encoding="utf-8")


def test_the_report_gives_each_labelled_claims_verdict(tmp_path: Path) -> None:
    # Three live runs' verdicts are compared claim by claim (task 9.2, ADR-0024 2026-11-09).
    questions, claims, runs = _runs()
    info = RunInfo(STARTED, "v1", "test", "test", "live", "localhost:4000")

    metrics = compute(load_suite(), questions, claims, runs)
    _, json_path = write_report(metrics, runs, info, tmp_path)

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["verdicts"] == {"c-01": "supported"}


def test_a_replay_must_reproduce_the_recorded_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agents_cli, "OUTCOMES_FILE", tmp_path / "outcomes.json")
    _, _, runs = _runs()
    recorded = outcomes_of(runs, UsageTally())

    assert agents_cli._outcomes("replay", recorded) is False
    assert "no recorded outcomes yet" in capsys.readouterr().out

    assert agents_cli._outcomes("record", recorded) is True
    assert agents_cli._outcomes("replay", recorded) is True
    # A live run writes nothing and compares nothing.
    assert agents_cli._outcomes("live", {}) is True

    failed, referral = runs.shown
    changed = replace(
        runs, shown=(failed, replace(referral, run=replace(referral.run, referral=None)))
    )
    assert agents_cli._outcomes("replay", outcomes_of(changed, UsageTally())) is False
    assert "1 outcome(s) differ from the recording: runs/out-04" in capsys.readouterr().out


def _run(mode: EvalMode, *only: str) -> agents_cli._Run:
    settings = agents_cli._settings("replay", "postgresql://u:p@localhost:5432/x_test")
    assert settings is not None
    return agents_cli._Run(settings, "postgresql://u:p@localhost:5432/x_test", mode, only)


def test_only_the_chosen_cases_call_the_gateway() -> None:
    one = _run("record", "answer/in-01", "judge/")

    assert one._mode_of("answer/in-01") == "record"
    assert one._mode_of("answer/in-02") == "replay"
    # A key is no prefix: in-01 doesn't choose in-010.
    assert one._mode_of("answer/in-010") == "replay"
    assert one._mode_of("judge/c-01") == "record"
    assert _run("live", "explain/")._mode_of("explain/mikael-housing_allowance-2026-07-01") == (
        "live"
    )
    assert _run("record")._mode_of("draft/appeal-aleksi-yleistuki") == "record"
    assert _run("replay")._mode_of("answer/in-01") == "replay"


def test_an_only_key_that_matched_no_case_is_named() -> None:
    run = _run("record", "answer/in-01", "answer/in-99", "draft/")
    run.keys += ["answer/in-01", "answer/in-02", "judge/c-01"]

    assert run.unmatched() == ["answer/in-99", "draft/"]


def test_a_stopped_run_exits_2_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def stopped(self: agents_cli._Run, eval_set: object) -> None:
        raise ModelsStoppedError("judge/c-07", "budget_exceeded")

    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/x_test")
    monkeypatch.setattr(agents_cli, "_migrate", lambda url: None)
    monkeypatch.setattr(agents_cli._Run, "evaluate", stopped)
    monkeypatch.setattr(agents_cli, "OUTCOMES_FILE", tmp_path / "outcomes.json")
    monkeypatch.setattr(agents_cli, "REPORTS_DIR", tmp_path / "reports")

    assert evals_main.main(["agents"]) == 2

    assert "stopped at judge/c-07 (budget_exceeded)" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_a_rating_sheet_is_written_from_a_recorded_run_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("RAINDEER_TEST_DATABASE_URL", "postgresql://u:p@localhost:5432/x_test")

    assert evals_main.main(["agents", "--live", "--rating-sheet"]) == 2
    assert "--rating-sheet rates a recorded run" in capsys.readouterr().err


def test_the_report_gives_the_owners_rating_or_why_there_is_none(tmp_path: Path) -> None:
    questions, claims, runs = _runs()
    info = RunInfo(STARTED, "v1", "test", "test", "replay", None)
    rated = OwnerRating(
        found=True, answers=2, claims=4, supported=3, by_language={"fi": (2, 2), "sv": (1, 2)}
    )
    unrated = OwnerRating(found=True, answers=2, claims=2, unrated=2)

    markdown_path, json_path = write_report(
        compute(load_suite(), questions, claims, runs, rated), runs, info, tmp_path
    )
    markdown = markdown_path.read_text(encoding="utf-8")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    write_report(compute(load_suite(), questions, claims, runs, unrated), runs, info, tmp_path)
    unrated_markdown = markdown_path.read_text(encoding="utf-8")

    assert "| owner-rated supported | 0.750 | ≥ 0.95 | **FAIL** |" in markdown
    assert "3 of 4 shown claims in 2 sampled answers rated supported: 0.750" in markdown
    assert "| sv | 2 | 1 | 0.500 |" in markdown
    assert data["owner_rating"]["by_language"]["fi"] == {"supported": 2, "claims": 2}
    assert "| owner-rated supported | - | ≥ 0.95 | not run |" in unrated_markdown
    assert "Not scored: 2 claim(s) unrated." in unrated_markdown
