"""`just eval retrieval [--record | --live]`: ingest the fixtures, ask the questions, score, report.

- default, replay: query embeddings and reranks from the cassette
  `evals/fixtures/llm/retrieval/queries.json.gz`, on any machine with the test database; refuses
  to run without it;
- `--record`: calls the gateway (the owner's machine) and rewrites the cassette and the recorded
  outcomes next to it (`outcomes.json`), which a replay must reproduce (task 5.13b);
- `--live`: calls the gateway but records into a temporary directory; nothing under
  evals/fixtures changes.

The corpus is ingested from the recorded fixtures into the test database
(RAINDEER_TEST_DATABASE_URL), its chunks embedded from the corpus-sync cassette, all in one
transaction that is rolled back: the database is left as it was. Every question's accepted
wordings are checked before the first query goes out. Writes
`evals/reports/eval-retrieval-<date>…` (`report.report_stem`). Exit code: 0 when the gate passes,
every question was reranked and a replay reproduced the recorded outcomes, 1 when not, 2 on bad
usage, missing settings, a missing or stale
cassette, or a database that already holds the corpus.
"""

import argparse
import asyncio
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.corpus.__main__ import EMBED_CASSETTE
from raindeer.corpus.__main__ import RERECORD_HINT as CORPUS_RERECORD_HINT
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.outcomes import (
    Outcome,
    differing,
    outcomes_of,
    read_outcomes,
    write_outcomes,
)
from raindeer.evals.retrieval.questions import QuestionsError, QuestionSet, load_questions
from raindeer.evals.retrieval.report import EvalMode, RunInfo, write_report
from raindeer.evals.retrieval.runner import (
    CorpusNotEmptyError,
    IncompleteCorpusError,
    UnservedSectionError,
    ask,
    ensure_empty,
    ingest_fixtures,
)
from raindeer.evals.retrieval.scoring import QuestionRun, Stage, compute
from raindeer.evals.retrieval.suite import SuiteError, load_suite
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelRequestError, ModelUnavailableError
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.smoke.report import gateway_label
from raindeer.llm.tracing import ModelTracer

REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"
QUERY_CASSETTE: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "retrieval" / "queries.json.gz"
# Next to whichever cassette the run uses.
OUTCOMES_NAME: Final = "outcomes.json"
RERECORD_HINT: Final = (
    "just eval retrieval --record (live embed and rerank aliases, owner's machine)"
)
ALEMBIC_INI: Final = REPO_DIR / "backend" / "alembic.ini"


class _Refused(Exception):
    """The run can't start or go on; the message says why."""

    def __init__(self, message: str, *, cassette_written: bool = False) -> None:
        super().__init__(message)
        # Whether the query cassette may have been rewritten before the run stopped.
        self.cassette_written = cassette_written


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    mode: EvalMode = "record" if args.record else "live" if args.live else "replay"
    cassette: Path = args.cassette
    if mode == "replay" and not cassette.is_file():
        print(
            f"eval retrieval: no query cassette at {cassette}; a replay needs it. "
            f"Record it with {RERECORD_HINT}.",
            file=sys.stderr,
        )
        return 2
    try:
        suite = load_suite()
        questions = load_questions()
    except (SuiteError, QuestionsError) as error:
        print(f"eval retrieval: {error}", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
        settings = _settings(mode, database_url)
        _migrate(database_url)
        started_at = datetime.now(UTC)
        if mode == "live":
            with tempfile.TemporaryDirectory(prefix="eval-retrieval-") as directory:
                runs = asyncio.run(
                    _run(
                        settings,
                        database_url,
                        "record",
                        Path(directory) / cassette.name,
                        questions,
                    )
                )
        else:
            runs = asyncio.run(_run(settings, database_url, mode, cassette, questions))
    except _Refused as error:
        print(f"eval retrieval: {error}", file=sys.stderr)
        if mode == "record" and error.cassette_written:
            # The transport rewrites the cassette after every answer, so it holds part of a run.
            print(
                f"eval retrieval: {cassette} holds a partial recording: restore it with "
                f"`git checkout -- {cassette}` or record again",
                file=sys.stderr,
            )
        return 2
    metrics = compute(runs, suite.thresholds.recall_at_5_fin_reranked)
    outcomes_file = cassette.with_name(OUTCOMES_NAME)
    reproduced = True
    if mode == "record":
        write_outcomes(outcomes_file, outcomes_of(runs))
    elif mode == "replay":
        try:
            reproduced = _reproduced(outcomes_of(runs), outcomes_file)
        except (ValueError, KeyError) as error:
            print(f"eval retrieval: {outcomes_file}: unreadable ({error})", file=sys.stderr)
            return 2
    run = RunInfo(
        started_at=started_at,
        suite_version=suite.version,
        questions_version=questions.version,
        mode=mode,
        gateway=None if mode == "replay" else gateway_label(settings.llm_base_url),
    )
    markdown_path, json_path = write_report(metrics, runs, run, args.report_dir)
    gate = metrics.gate
    result = {True: "pass", False: "FAIL", None: "not run"}[gate.passed]
    value = "-" if gate.value is None else f"{gate.value:.3f}"
    print(f"\n{result:8} {gate.label}: {value} (threshold {gate.threshold})")
    if metrics.unreranked:
        print(f"FAIL     not reranked: {', '.join(metrics.unreranked)}")
    print(f"report: {markdown_path}\n        {json_path}")
    return 1 if metrics.failed or not reproduced else 0


def _reproduced(replayed: dict[str, Outcome], outcomes_file: Path) -> bool:
    """False when the replay's ranks differ from the recording's: the code that searches or
    scores changed what the recording measured."""
    recorded = read_outcomes(outcomes_file)
    if not recorded:
        print(f"eval retrieval: no recorded outcomes yet ({RERECORD_HINT})")
        return True
    changed = differing(replayed, recorded)
    if changed:
        print(
            f"eval retrieval: {len(changed)} question(s) differ from the recording: "
            + ", ".join(changed),
            file=sys.stderr,
        )
    return not changed


def _test_database_url() -> str:
    url = os.environ.get("RAINDEER_TEST_DATABASE_URL")
    if not url:
        raise _Refused("RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example)")
    # The same guard as the tests: the run writes the corpus, then rolls it back.
    name = urlsplit(url).path.lstrip("/")
    if not name.endswith("_test"):
        raise _Refused(f"RAINDEER_TEST_DATABASE_URL must name a *_test database, not {name!r}")
    return url


def _settings(mode: EvalMode, database_url: str) -> Settings:
    if mode == "replay":
        # A replay needs no gateway: placeholders, so it runs without the gateway's settings.
        return Settings(
            database_url=SecretStr(database_url),
            llm_base_url="http://gateway.replay.invalid",
            llm_api_key=SecretStr("replay-only-not-a-key"),
            llm_external_aliases=RECORDED_EXTERNAL_ALIASES,
        )
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        raise _Refused("RAINDEER_LLM_BASE_URL or _API_KEY not set")
    return settings


def _migrate(database_url: str) -> None:
    config = Config(str(ALEMBIC_INI))
    # env.py migrates this database instead of RAINDEER_DATABASE_URL.
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")


async def _run(
    settings: Settings,
    database_url: str,
    mode: LlmReplayMode,
    cassette: Path,
    questions: QuestionSet,
) -> list[QuestionRun]:
    # The corpus chunks always replay corpus-sync's cassette; only the queries record.
    corpus_llm = LlmClient.from_settings(
        settings,
        transport=ReplayTransport("replay", EMBED_CASSETTE, rerecord_hint=CORPUS_RERECORD_HINT),
        tracer=ModelTracer.disabled(),
    )
    query_llm = LlmClient.from_settings(
        settings,
        transport=ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT),
        tracer=ModelTracer.disabled() if mode == "replay" else None,
    )
    engine = create_async_engine(
        Settings(database_url=SecretStr(database_url)).sqlalchemy_url,
        poolclass=NullPool,
        hide_parameters=True,
    )
    asked = False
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
                asked = True
                runs = await ask(
                    factory,
                    questions,
                    embedder=query_llm,
                    reranker=query_llm,
                    on_run=_print_run,
                )
                # Deferred foreign keys are checked at commit, which never comes: check them here.
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                return runs
            finally:
                await transaction.rollback()
    except (
        CorpusNotEmptyError,
        IncompleteCorpusError,
        UnservedSectionError,
        CassetteMissError,
        ModelUnavailableError,
        ModelRequestError,
    ) as error:
        raise _Refused(str(error), cassette_written=asked) from None
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
        await query_llm.aclose()


def _print_run(run: QuestionRun) -> None:
    ranks = "  ".join(
        f"{stage.value} {'-' if (rank := run.rank(stage)) is None else rank:>2}" for stage in Stage
    )
    flag = "" if run.reranked else "  NOT RERANKED"
    print(f"{run.question_id}  {ranks}{flag}", flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just eval retrieval", description="Run the retrieval eval (task 5.13)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--record", action="store_true", help="call the gateway and rewrite the query cassette"
    )
    mode.add_argument(
        "--live", action="store_true", help="call the gateway without writing the cassette"
    )
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    parser.add_argument("--cassette", type=Path, default=QUERY_CASSETTE, help=argparse.SUPPRESS)
    return parser
