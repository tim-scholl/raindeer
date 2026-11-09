"""`just eval agents [--record | --live] [--only KEY ...]`: the agent eval (tasks 7.8b, 7.16).

Ingests the corpus fixtures into the test database (RAINDEER_TEST_DATABASE_URL), its chunks
embedded from the corpus-sync cassette, then prepares every case: a fresh seeded case file per
question, prompt and draft case, one per persona for its explanations and its labelled case
claims, every golden object resolved to its seeded row and every labelled legal claim's sections
to the versions served on its `as_of`. Then the real agents run each case (`wired.py`) and the
metrics score what they showed. All in one transaction that is rolled back.

- default, replay: answers from the cassettes under evals/fixtures/llm/agents/eval/, one per case
  (`answer/<question>`, `explain/<case>`, `draft/<case>`, `judge/<claim>`); the outcomes must
  match the recording's `outcomes.json`;
- `--record`: calls the gateway (the owner's machine), rewrites the cassettes it runs and
  `outcomes.json`;
- `--live`: calls the gateway and writes no cassette, for prompt iteration;
- `--only KEY`: with `--record` or `--live`, only these cases call the gateway (a key, or a
  prefix ending in `/` such as `answer/`); the others replay their cassettes.

Writes `evals/reports/eval-agents-<date>…` (`report.report_stem`). A spent budget or an
unavailable model stops the run (cassettes recorded so far are kept, nothing is reported).
Exit code: 0 when every gate a run measures passes and a replay reproduces the recording, 1
otherwise, 2 on bad usage, a missing setting, a set that doesn't match the seeded rows or the
corpus, a database that already holds the corpus, or a stopped run.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.evals.agents.claims import ClaimsError, load_claims
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    services_on,
)
from raindeer.evals.agents.metrics import Metrics, compute
from raindeer.evals.agents.outcomes import differing, outcomes_of, read_outcomes, write_outcomes
from raindeer.evals.agents.questions import QuestionsError, load_questions
from raindeer.evals.agents.rating import (
    RATING_FILE,
    OwnerRating,
    RatingError,
    read_sheet,
    sample,
    score,
    sheet_of,
    write_sheet,
)
from raindeer.evals.agents.report import RunInfo, write_report
from raindeer.evals.agents.runner import EvalSet, UnservedCitationError, prepare, run_agents
from raindeer.evals.agents.runs import EvalRuns
from raindeer.evals.agents.seeded import GoldenObjectError
from raindeer.evals.agents.suite import Suite, SuiteError, load_suite
from raindeer.evals.agents.usage import CountingTransport, UsageTally
from raindeer.evals.agents.wired import ModelsStoppedError, SetMismatchError, WiredAgents
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.report import EvalMode
from raindeer.evals.retrieval.runner import CorpusNotEmptyError, ensure_empty, ingest_fixtures
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.smoke.report import gateway_label
from raindeer.llm.tracing import ModelTracer

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "eval"
OUTCOMES_FILE: Final = CASSETTES_DIR / "outcomes.json"
REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"
RERECORD_HINT: Final = "rerun `just eval agents --record` against a live gateway"
KEY_PREFIXES: Final = ("answer/", "explain/", "draft/", "judge/")
# How many differing outcomes a replay names before it says how many more.
SHOWN_DIFFERENCES: Final = 10


def cassette_path(key: str) -> Path:
    return CASSETTES_DIR / f"{key}.json.gz"


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    mode: EvalMode = "record" if args.record else "live" if args.live else "replay"
    only: tuple[str, ...] = tuple(args.only or ())
    refused = _refused_only(only, mode)
    if refused is None and args.rating_sheet and mode == "live":
        refused = "--rating-sheet rates a recorded run: replay or --record"
    if refused is not None:
        print(f"eval agents: {refused}", file=sys.stderr)
        return 2
    try:
        suite = load_suite()
        eval_set = EvalSet(questions=load_questions(), claims=load_claims())
    except (SuiteError, QuestionsError, ClaimsError) as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    settings = _settings(mode, database_url)
    if settings is None:
        print("eval agents: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    if settings.llm_external_aliases != DEFAULT_EXTERNAL_ALIASES:
        # The replay checks the egress guard under the development mapping's set.
        print(
            "eval agents: records on the development mapping only, where every alias is "
            "external (RAINDEER_LLM_EXTERNAL_ALIASES)",
            file=sys.stderr,
        )
        return 2
    _migrate(database_url)
    started_at = datetime.now(UTC)
    run = _Run(settings, database_url, mode, only)
    try:
        runs, usage = asyncio.run(run.evaluate(eval_set))
    except (
        CorpusNotEmptyError,
        GoldenObjectError,
        UnservedCitationError,
        SetMismatchError,
    ) as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    except ModelsStoppedError as error:
        print(
            f"eval agents: stopped at {error.key} ({error.reason}); the cassettes recorded so far "
            "are kept, nothing is reported",
            file=sys.stderr,
        )
        return 2
    except CassetteMissError as error:
        print(f"eval agents: the replay asked what the recording didn't: {error}", file=sys.stderr)
        return 1
    for key in run.unmatched():
        print(f"eval agents: --only {key} matched no case; nothing called the gateway for it")
    reproduced = _outcomes(mode, outcomes_of(runs, usage))
    try:
        owner_rating = _owner_rating(suite, eval_set, runs, mode, write=args.rating_sheet)
    except RatingError as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    metrics = compute(suite, eval_set.questions, eval_set.claims, runs, owner_rating)
    info = RunInfo(
        started_at=started_at,
        suite_version=suite.version,
        questions_version=eval_set.questions.version,
        claims_version=eval_set.claims.version,
        mode=mode,
        gateway=None if mode == "replay" else gateway_label(settings.llm_base_url),
    )
    markdown_path, json_path = write_report(metrics, runs, info, REPORTS_DIR, usage)
    _print_summary(suite, metrics)
    print(f"report: {markdown_path}\n        {json_path}")
    return 1 if metrics.failed or not reproduced else 0


def _owner_rating(
    suite: Suite, eval_set: EvalSet, runs: EvalRuns, mode: EvalMode, *, write: bool
) -> OwnerRating | None:
    """The owner's rating of the run's sample; None for a live run, which rates nothing
    recorded. Raises RatingError for a malformed sheet."""
    if mode == "live":
        return None
    sampled = sample(eval_set.questions, runs, suite.owner_rating_sample)
    sheet = read_sheet(RATING_FILE)
    if write:
        sheet = sheet_of(suite.version, eval_set.questions, sampled, previous=sheet)
        write_sheet(RATING_FILE, sheet)
        print(f"rating sheet: {RATING_FILE} ({len(sheet.answers)} answers)")
    return score(sheet, sampled)


def _refused_only(only: Sequence[str], mode: EvalMode) -> str | None:
    if any(not key.startswith(KEY_PREFIXES) for key in only):
        return "--only takes answer/, explain/, draft/ or judge/ and a case, e.g. answer/in-01"
    if only and mode == "replay":
        return "--only picks the cases --record or --live call the gateway for"
    return None


def _settings(mode: EvalMode, database_url: str) -> Settings | None:
    if mode == "replay":
        # A replay needs no gateway: placeholders. External aliases as recorded on the
        # development mapping, so the egress guard checks what it checked then.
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
    # Every case key a client was made for.
    keys: list[str] = field(default_factory=list)

    async def evaluate(self, eval_set: EvalSet) -> tuple[EvalRuns, UsageTally]:
        """Raises ModelsStoppedError, CassetteMissError, and the set's mismatch errors."""
        usage = UsageTally()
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
                    print("seeding the case files …", flush=True)
                    prepared = await prepare(services_on(factory), eval_set)
                    agents = WiredAgents(lambda key: self._client(key, usage))
                    runs = await run_agents(prepared, agents, on_step=_print_step)
                    await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()
            await corpus_llm.aclose()
        return runs, usage

    def _client(self, key: str, usage: UsageTally) -> LlmClient:
        self.keys.append(key)
        mode = self._mode_of(key)
        cassette = None if mode == "live" else cassette_path(key)
        replay = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
        transport = CountingTransport(replay, usage)
        tracer = ModelTracer.disabled() if mode == "replay" else None
        return LlmClient.from_settings(self.settings, transport=transport, tracer=tracer)

    def _mode_of(self, key: str) -> LlmReplayMode:
        """Only the chosen cases call the gateway; the others replay."""
        if self.mode == "replay":
            return "replay"
        if self.only and not any(_matches(key, o) for o in self.only):
            return "replay"
        return "record" if self.mode == "record" else "live"

    def unmatched(self) -> list[str]:
        return [o for o in self.only if not any(_matches(key, o) for key in self.keys)]


def _matches(key: str, only: str) -> bool:
    """`only` is a case key, or a prefix ending in `/`."""
    return key == only or (only.endswith("/") and key.startswith(only))


def _outcomes(mode: EvalMode, outcomes: dict[str, object]) -> bool:
    """Writes a recording's outcomes; False when a replay's differ from them."""
    if mode == "record":
        write_outcomes(OUTCOMES_FILE, outcomes)
        return True
    if mode == "live":
        return True
    recorded = read_outcomes(OUTCOMES_FILE)
    if recorded is None:
        print("eval agents: no recorded outcomes yet (just eval agents --record)")
        return False
    found = differing(recorded, outcomes)
    if found:
        shown = ", ".join(found[:SHOWN_DIFFERENCES])
        more = len(found) - SHOWN_DIFFERENCES
        print(
            f"eval agents: {len(found)} outcome(s) differ from the recording: {shown}"
            + (f" and {more} more" if more > 0 else "")
        )
    return not found


def _print_step(step: str) -> None:
    print(step, flush=True)


def _print_summary(suite: Suite, metrics: Metrics) -> None:
    for gate in metrics.gates:
        if gate.passed is None:
            result = "FAIL (nothing to check)" if gate.measured else "not run"
        else:
            result = "pass" if gate.passed else "FAIL"
        value = "-" if gate.value is None else f"{gate.value:.3f}"
        print(f"{gate.label:45} {value:>7}  {result}")
    print(f"suite {suite.version}: {'FAILED' if metrics.failed else 'passed'}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval agents",
        description="The agent eval (tasks 7.8b, 7.16): the chat agent, the explainer, the "
        "drafter and the verifier on the seeded personas and the corpus fixtures.",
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
        metavar="KEY",
        help="with --record or --live, call the gateway only for this case (answer/in-01) or "
        "these cases (answer/); the others replay",
    )
    parser.add_argument(
        "--rating-sheet",
        action="store_true",
        help="write the owner's rating sheet for this run's sample (replay or --record)",
    )
    return parser
