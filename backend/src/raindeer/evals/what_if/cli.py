"""`just eval what_if [--record | --live] [--only CASE ...]`: the What if eval (task 11.8, D12).

Ingests the corpus fixtures into the test database (RAINDEER_TEST_DATABASE_URL), its chunks
embedded from the corpus-sync cassette, seeds the reviewed parameters, then asks each case of
`evals/golden/what_if/questions.yaml` as 11.6's recorded turns are asked (`runner.py`) and scores
the turns (`metrics.py`). All in one transaction that is rolled back.

- default, replay: answers from the cassettes under evals/fixtures/llm/what_if/eval/, one per
  case; the outcomes must match the recording's `outcomes.json`;
- `--record`: calls the gateway (the development mapping), rewrites the cassettes it runs and
  writes each case's outcome as it ends;
- `--live`: calls the gateway and writes no cassette; each live case prints its shown claims,
  estimates and what was left out (task Q.4), as nothing else keeps them;
- `--only CASE`: with `--record`, only these cases call the gateway and the others replay; with
  `--live`, only these cases run (task Q.4), so the invariants and gates are read on that subset
  alone and a gate with nothing to measure fails;
- `--rating-sheet`: with a replay or `--record`, writes the owner's rating sheet for the run's
  sample (`rating.py`, task 11.10a), keeping the ratings of unchanged answers. Every replay and
  recording reads the sheet back into the report, against its gate (task 11.10b);
- `--rewrite-outcomes`: a replay that, once it reproduces the recorded outcomes, writes them anew
  with what the outcomes have since kept besides (the written estimates' `benefit` and `month`)
  and the report under the recording's name. It calls no gateway.

Writes `evals/reports/eval-what-if-<date>…` (`report.report_stem`). A spent budget or an
unavailable model stops the run: the cassettes and outcomes recorded so far are kept, nothing is
reported. Exit code: 0 when every invariant and gate holds (`metrics.py`) and a replay reproduces
the recording, 1 otherwise, 2 on bad usage, a missing setting, a case file the seeded file or the
engine doesn't match, a database that already holds the corpus, or a stopped run.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.domain.chat import ChatAnswerContent
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    services_on,
)
from raindeer.evals.agents.rating import RatingError
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.report import EvalMode
from raindeer.evals.retrieval.runner import CorpusNotEmptyError, ensure_empty, ingest_fixtures
from raindeer.evals.what_if.chat_cases import seed_reviewed_parameters
from raindeer.evals.what_if.metrics import Metrics, compute
from raindeer.evals.what_if.outcomes import (
    Outcomes,
    differing,
    outcomes_of,
    read_outcomes,
    with_case,
    write_outcomes,
)
from raindeer.evals.what_if.questions import (
    QuestionsError,
    QuestionSet,
    WhatIfQuestion,
    load_questions,
)
from raindeer.evals.what_if.rating import (
    RATING_FILE,
    WhatIfRating,
    read_sheet,
    sample,
    score,
    sheet_of,
    shown_answer,
    write_sheet,
)
from raindeer.evals.what_if.report import RunInfo, write_report
from raindeer.evals.what_if.runner import ModelsStoppedError, SetMismatchError, run_cases
from raindeer.evals.what_if.runs import CaseRun
from raindeer.evals.what_if.suite import Suite, SuiteError, load_suite
from raindeer.evals.what_if.written import CaseTally
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.smoke.report import gateway_label
from raindeer.llm.tracing import ModelTracer

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "what_if" / "eval"
OUTCOMES_FILE: Final = CASSETTES_DIR / "outcomes.json"
REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"
RERECORD_HINT: Final = "rerun `just eval what_if --record --only CASE` against a live gateway"
# How many differing outcomes a replay names before it says how many more.
SHOWN_DIFFERENCES: Final = 10


def cassette_path(case_id: str) -> Path:
    return CASSETTES_DIR / f"{case_id}.json.gz"


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    mode: EvalMode = "record" if args.record else "live" if args.live else "replay"
    only: tuple[str, ...] = tuple(args.only or ())
    rewrite: bool = args.rewrite_outcomes
    rating_sheet: bool = args.rating_sheet
    if rating_sheet and mode == "live":
        print(
            "eval what_if: --rating-sheet rates a recorded run: replay or --record",
            file=sys.stderr,
        )
        return 2
    if rewrite and mode != "replay":
        print("eval what_if: --rewrite-outcomes replays; it records nothing", file=sys.stderr)
        return 2
    if only and mode == "replay":
        print(
            "eval what_if: --only picks the cases --record or --live call the gateway for",
            file=sys.stderr,
        )
        return 2
    try:
        suite = load_suite()
        questions = load_questions()
    except (SuiteError, QuestionsError) as error:
        print(f"eval what_if: {error}", file=sys.stderr)
        return 2
    unknown = sorted(set(only) - {case.id for case in questions.cases})
    if unknown:
        print(f"eval what_if: --only names no case: {', '.join(unknown)}", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"eval what_if: {error}", file=sys.stderr)
        return 2
    settings = _settings(mode, database_url)
    if settings is None:
        print("eval what_if: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    if settings.llm_external_aliases != DEFAULT_EXTERNAL_ALIASES:
        # The replay checks the egress guard under the development mapping's set.
        print(
            "eval what_if: records on the development mapping only, where every alias is "
            "external (RAINDEER_LLM_EXTERNAL_ALIASES)",
            file=sys.stderr,
        )
        return 2
    _migrate(database_url)
    return _evaluate(
        suite,
        questions,
        settings,
        database_url,
        mode,
        only,
        rewrite=rewrite,
        rating_sheet=rating_sheet,
    )


def _evaluate(
    suite: Suite,
    questions: QuestionSet,
    settings: Settings,
    database_url: str,
    mode: EvalMode,
    only: tuple[str, ...],
    *,
    rewrite: bool = False,
    rating_sheet: bool = False,
) -> int:
    started_at = datetime.now(UTC)
    run = _Run(settings, database_url, mode, only)
    # A live run writes nothing, so it asks only its chosen cases; a recording replays the
    # others for the outcomes it writes.
    cases = questions.cases
    if mode == "live" and only:
        cases = tuple(case for case in cases if case.id in only)
    try:
        runs = asyncio.run(run.evaluate(cases))
    except (CorpusNotEmptyError, SetMismatchError) as error:
        print(f"eval what_if: {error}", file=sys.stderr)
        return 2
    except ModelsStoppedError as error:
        print(
            f"eval what_if: stopped at {error.key} ({error.reason}); the cassettes and outcomes "
            "recorded so far are kept, nothing is reported",
            file=sys.stderr,
        )
        return 2
    except CassetteMissError as error:
        print(f"eval what_if: the replay asked what the recording didn't: {error}", file=sys.stderr)
        return 1
    reproduced = _outcomes(mode, runs, rewrite=rewrite)
    if rewrite and not reproduced:
        print("eval what_if: nothing rewritten", file=sys.stderr)
        return 1
    try:
        rating = _owner_rating(suite, runs, mode, write=rating_sheet)
    except RatingError as error:
        print(f"eval what_if: {error}", file=sys.stderr)
        return 2
    metrics = compute(suite, runs, rating)
    info = RunInfo(
        started_at=started_at,
        suite_version=suite.version,
        questions_version=questions.version,
        mode=mode,
        gateway=None if mode == "replay" else gateway_label(settings.llm_base_url),
        rewritten=rewrite,
    )
    markdown_path, json_path = write_report(metrics, runs, info, REPORTS_DIR, rating)
    _print_summary(suite, metrics)
    print(f"report: {markdown_path}\n        {json_path}")
    return 1 if metrics.failed or not reproduced else 0


def _owner_rating(
    suite: Suite, runs: Sequence[CaseRun], mode: EvalMode, *, write: bool
) -> WhatIfRating | None:
    """The owner's rating of the run's sample; None for a live run, which rates nothing
    recorded. Raises RatingError for a malformed sheet."""
    if mode == "live":
        return None
    sampled = sample(runs, suite.owner_rating_sample)
    sheet = read_sheet(RATING_FILE)
    if write:
        sheet = sheet_of(suite.version, sampled, sheet)
        write_sheet(RATING_FILE, sheet)
        print(f"rating sheet: {RATING_FILE} ({len(sheet.answers)} answers)")
    return score(sheet, sampled)


def _settings(mode: EvalMode, database_url: str) -> Settings | None:
    if mode == "replay":
        # A replay needs no gateway: placeholders, and the development mapping's external
        # aliases, so the egress guard checks what it checked when recording.
        return Settings(
            database_url=SecretStr(database_url),
            llm_base_url="http://gateway.replay.invalid",
            llm_api_key=SecretStr("replay-only-not-a-key"),
            llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
        )
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        return None
    return settings


@dataclass
class _Run:
    settings: Settings
    database_url: str
    mode: EvalMode
    only: tuple[str, ...]
    # A recording's outcomes, written as each case ends.
    recorded: Outcomes | None = field(default=None)

    async def evaluate(self, cases: Sequence[WhatIfQuestion]) -> list[CaseRun]:
        """Raises ModelsStoppedError, SetMismatchError, CassetteMissError, CorpusNotEmptyError."""
        corpus_llm = corpus_client(self.settings)
        engine = create_async_engine(
            Settings(database_url=SecretStr(self.database_url)).sqlalchemy_url,
            poolclass=NullPool,
            hide_parameters=True,
        )
        try:
            async with engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    factory = async_sessionmaker(
                        bind=connection,
                        join_transaction_mode="create_savepoint",
                        expire_on_commit=False,
                        class_=AsyncSession,
                    )
                    await ensure_empty(factory)
                    print("ingesting the corpus fixtures …", flush=True)
                    await ingest_fixtures(factory, corpus_llm)
                    await seed_reviewed_parameters(factory)
                    runs = await run_cases(services_on(factory), cases, self.client, self._ended)
                    await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()
            await corpus_llm.aclose()
        return runs

    def client(self, case_id: str, tally: CaseTally) -> LlmClient:
        mode = self.mode_of(case_id)
        cassette = None if mode == "live" else cassette_path(case_id)
        replay = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
        transport = tally.transport(replay)
        tracer = ModelTracer.disabled() if mode == "replay" else None
        return LlmClient.from_settings(self.settings, transport=transport, tracer=tracer)

    def mode_of(self, case_id: str) -> LlmReplayMode:
        """Only the chosen cases call the gateway; in a recording the others replay (a live run
        with `--only` asks only the chosen ones)."""
        if self.mode == "replay" or (self.only and case_id not in self.only):
            return "replay"
        return "record" if self.mode == "record" else "live"

    def _ended(self, run: CaseRun) -> None:
        _print_case(run)
        if self.mode_of(run.case.id) == "live":
            # A live run writes no cassette: what it said is read here or not at all.
            _print_answer(run)
        if self.mode == "record":
            if self.recorded is None:
                self.recorded = read_outcomes(OUTCOMES_FILE) or {}
            self.recorded = with_case(self.recorded, run)
            write_outcomes(OUTCOMES_FILE, self.recorded)


def _outcomes(mode: EvalMode, runs: list[CaseRun], *, rewrite: bool = False) -> bool:
    """Writes a recording's outcomes; False when a replay's differ from them. A rewrite compares
    what the recording kept and, when it is reproduced, writes the replay's outcomes."""
    replayed = outcomes_of(runs)
    if mode == "record":
        write_outcomes(OUTCOMES_FILE, replayed)
        return True
    if mode == "live":
        return True
    recorded = read_outcomes(OUTCOMES_FILE)
    if recorded is None:
        print("eval what_if: no recorded outcomes yet (just eval what_if --record)")
        return False
    found = differing(recorded, _as_recorded(replayed, recorded) if rewrite else replayed)
    if rewrite and not found:
        write_outcomes(OUTCOMES_FILE, replayed)
    if found:
        shown = ", ".join(found[:SHOWN_DIFFERENCES])
        more = len(found) - SHOWN_DIFFERENCES
        print(
            f"eval what_if: {len(found)} outcome(s) differ from the recording: {shown}"
            + (f" and {more} more" if more > 0 else "")
        )
    return not found


def _as_recorded(replayed: Outcomes, recorded: Outcomes) -> Outcomes:
    """The replay's outcomes with only the keys each recorded case has."""
    cases: dict[str, Any] = replayed.get("cases", {})
    kept: dict[str, Any] = recorded.get("cases", {})
    return {
        **replayed,
        "cases": {
            id: {k: v for k, v in case.items() if k in kept.get(id, case)}
            for id, case in cases.items()
        },
    }


def _print_case(run: CaseRun) -> None:
    outcome = run.recorded.outcome
    if not isinstance(outcome, ChatAnswerContent):
        summary = f"failed ({outcome.error.value})"
    elif outcome.referral is not None:
        summary = f"referral {outcome.referral}"
    else:
        summary = (
            f"{len(outcome.claims)} shown, {outcome.removed_claims} left out, "
            f"{len(outcome.simulations)} simulation(s), {len(outcome.estimates)} estimate(s)"
        )
    tokens = sum(u.prompt_tokens + u.completion_tokens for u in run.usage.by_alias.values())
    print(f"{run.case.id}: {summary}; {tokens} tokens", flush=True)


def _print_answer(run: CaseRun) -> None:
    """The shown claims and estimates as the rating sheet gives them, then what was left out."""
    answer = shown_answer(run)
    if answer is not None:
        for claim in answer.claims:
            print(f"  claim: {claim.text}  <- {', '.join(claim.cites)}")
        for key, text in answer.sources.items():
            if key.startswith("estimate "):
                print(f"  {key}:\n" + "\n".join(f"    {line}" for line in text.splitlines()))
    for outcome in run.recorded.claim_outcomes:
        if outcome.refusal is not None:
            print(f"  left out: refused ({outcome.refusal.value})")
        elif outcome.judgement is None:
            print("  left out: the judge's answer was invalid")
        elif not outcome.kept:
            judged = outcome.judgement
            print(f"  left out: {judged.verdict.value} ({judged.reason.value})")
    for number, estimate in enumerate(run.recorded.estimate_outcomes, start=1):
        if estimate.refusal is not None:
            print(f"  estimate {number}: refused ({estimate.refusal.value})")
        elif estimate.verification is not None and not estimate.kept:
            verdicts = ", ".join(
                f"{j.verdict.value} ({j.reason.value})" if j is not None else "invalid"
                for j in estimate.verification.judgements
            )
            print(f"  estimate {number}: not kept: {verdicts}")


def _print_summary(suite: Suite, metrics: Metrics) -> None:
    for invariant in metrics.invariants:
        result = "pass" if invariant.passed else "FAIL"
        print(f"{invariant.label:65} {invariant.value:.3f}  {result}")
    for gate in metrics.gates:
        result = "FAIL" if gate.failed else "not run" if gate.passed is None else "pass"
        print(f"{gate.label:65} {gate.shown:>5}  {result}")
    total = metrics.total
    print(
        f"engine cases matched {total.engine_matched}/{total.engine_cases}, estimate cases "
        f"shown {total.estimate_cases_shown}/{total.estimate_cases} (within a euro "
        f"{total.estimate_cases_within}), referrals right {total.referrals_right}/"
        f"{total.referral_cases}"
    )
    print(f"suite {suite.version}: {'FAILED' if metrics.failed else 'passed'}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval what_if",
        description="The What if eval (task 11.8): the What if assistant on the TEST personas.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--record", action="store_true", help="call the gateway and rewrite the cassettes"
    )
    modes.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    parser.add_argument(
        "--only",
        action="append",
        metavar="CASE",
        help="with --record or --live, call the gateway only for this case (cat-01); the "
        "others replay",
    )
    parser.add_argument(
        "--rating-sheet",
        action="store_true",
        help="write the owner's rating sheet for this run's sample (replay or --record)",
    )
    parser.add_argument(
        "--rewrite-outcomes",
        action="store_true",
        help="replay; once the recorded outcomes are reproduced, write them anew with the "
        "written estimates and the report under the recording's name",
    )
    return parser
