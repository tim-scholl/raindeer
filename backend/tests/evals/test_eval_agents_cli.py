"""`just eval agents` (task 7.8b): what it refuses before touching a database, that `all` leaves it
out until 7.16, and the report it will write."""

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
from raindeer.evals.agents.claims import ClaimSet, load_claims
from raindeer.evals.agents.metrics import compute
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.report import RunInfo, report_stem, write_report
from raindeer.evals.agents.runs import AgentRun, EvalRuns, RunKind, ShownRun
from raindeer.evals.agents.suite import load_suite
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


def test_all_leaves_the_agent_eval_out_until_its_agents_are_wired() -> None:
    assert "agents" in evals_main.SUITES
    assert "agents" not in evals_main.ALL
    assert set(evals_main.ALL) == set(evals_main.SUITES) - {"agents"}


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
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["failed"] is True
    assert data["wrong_referrals"] == {"out-04": "legal_aid"}
    assert [r["id"] for r in data["runs"]] == ["in-01", "out-04"]
    assert {g["name"]: g["passed"] for g in data["gates"]}["owner_rated_supported"] is None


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
