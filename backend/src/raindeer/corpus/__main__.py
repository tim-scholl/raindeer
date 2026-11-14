"""`just corpus-sync`: sync the corpus acts from Finlex, or from the recorded fixtures (task 5.7),
then embed the chunks that wait for a vector (`embed_chunks`, task 5.9).

Writes through `ingest_statute` into the database named by RAINDEER_DATABASE_URL and stores each
version's XML in the `corpus` bucket. A Finlex sync embeds live; `--fixtures` replays the committed
embedding cassette, so it runs without a model; `--reembed` embeds every chunk again (a new model
behind the embed alias). `--fixtures --record` records that cassette live from the fixtures and
writes no database or bucket (task 5.9). The cassette answers a fresh sync of the whole fixture
set; on a database that holds only part of it, other chunks wait and their batches miss. Both
need the gateway settings (`RAINDEER_LLM_BASE_URL`, `RAINDEER_LLM_API_KEY`), as the eval runners
do. `--backfill` gives stored section versions the stages' rows they lack (references, chunks of
the current format; task 5.15) before the embedding; on a database synced from the fixtures,
`--fixtures --backfill` replays the cassette like a fresh sync. Prints the run report; `--report`
also writes it to `evals/reports/corpus-sync-<date>.md`. `--parameters` syncs nothing and seeds
`corpus/parameters.yaml` through `seed_parameters` (task 6.1), on a synced corpus; no model.

Exit code 0 when every statute synced and every chunk has a vector; 1 when Finlex didn't serve a
listed version (statutes synced before it stay written, nothing is embedded); 2 on a missing
setting or a wrong option; 3 when the statutes are written but the embedding model was
unavailable or the gateway's budget is spent (the next run fills the vectors; a `--reembed` needs
another `--reembed`), or a recording was cut short; 4 when the fixture cassette has no answer
(statutes stay written); 5 when the parameter seed was refused (every problem printed, nothing
written).
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from raindeer.commands._framework.context import HELSINKI, Actor, Clock, SystemClock
from raindeer.commands.corpus.backfill_stages import BackfillStage
from raindeer.commands.corpus.embed_chunks import EmbedOutcome, embed_chunks
from raindeer.commands.corpus.seed_parameters import (
    ParameterSeedError,
    SeedOutcome,
    load_seed,
    seed_parameters,
)
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.corpus.finlex import FinlexClient, FinlexConfigMissingError
from raindeer.corpus.ingest import (
    BACKFILL,
    FinlexSource,
    FixtureSource,
    IncompleteSyncError,
    StatuteSync,
    VersionSource,
    chunk_texts,
    render_report,
    sync_statute,
)
from raindeer.corpus.ingest_chunks import chunk_format, record_embeddings
from raindeer.corpus.snapshots import S3CorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.domain.corpus import Language, StatuteId
from raindeer.domain.ids import new_id
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import LlmConfigMissingError, ModelRequestError, ModelUnavailableError
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.tracing import ModelTracer

REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"
EMBED_CASSETTE: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "corpus" / "embeddings.json.gz"
RERECORD_HINT: Final = "just corpus-sync --fixtures --record (live embed alias, owner's machine)"
ACTOR: Final = Actor.system("corpus-sync")


def _llm_client(settings: Settings, *, fixtures: bool, record: bool = False) -> LlmClient:
    """Live for a Finlex sync; the committed cassette for the fixtures, replayed or recorded."""
    if not fixtures:
        return LlmClient.from_settings(settings, transport=ReplayTransport("live", None))
    mode: LlmReplayMode = "record" if record else "replay"
    transport = ReplayTransport(mode, EMBED_CASSETTE, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def report_path(reports_dir: Path, run_at: datetime) -> Path:
    return reports_dir / f"corpus-sync-{run_at.astimezone(HELSINKI).date()}.md"


async def _sync(
    statute_ids: Sequence[StatuteId],
    languages: Sequence[Language],
    fixtures: bool,
    clock: Clock,
    reembed: bool,
    backfill: Sequence[BackfillStage],
) -> tuple[list[StatuteSync], EmbedOutcome]:
    settings = get_settings()
    # First, so a missing gateway setting or user agent fails before anything else opens.
    llm = _llm_client(settings, fixtures=fixtures)
    try:
        client = None if fixtures else FinlexClient.from_settings(settings)
    except FinlexConfigMissingError:
        await llm.aclose()
        raise
    source: VersionSource = FixtureSource() if client is None else FinlexSource(client, clock)
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    snapshots = S3CorpusSnapshotStore.from_settings(settings)
    correlation_id = new_id()
    try:
        synced = [
            await sync_statute(
                statute_id,
                languages=languages,
                source=source,
                snapshots=snapshots,
                session_factory=session_factory,
                actor=ACTOR,
                clock=clock,
                backfill=backfill,
                correlation_id=correlation_id,
            )
            for statute_id in statute_ids
        ]
        # Over the whole corpus, after every statute committed: also fills what an earlier
        # run left without a vector.
        embedded = await embed_chunks(
            session_factory,
            llm,
            actor=ACTOR,
            text_format=chunk_format(),
            reembed=reembed,
            clock=clock,
            correlation_id=correlation_id,
        )
        return synced, embedded
    finally:
        if client is not None:
            await client.aclose()
        await llm.aclose()
        snapshots.close()
        await engine.dispose()


async def _record() -> tuple[int, int]:
    """Record the embedding cassette from every fixture; (chunk texts, requests)."""
    settings = get_settings()
    llm = _llm_client(settings, fixtures=True, record=True)
    try:
        texts = await chunk_texts(list(STATUTES), FixtureSource())
        return len(texts), await record_embeddings(llm, texts)
    finally:
        await llm.aclose()


def _record_main() -> int:
    try:
        texts, requests = asyncio.run(_record())
    except LlmConfigMissingError as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 2
    except (ModelUnavailableError, ModelRequestError) as error:
        # The transport rewrites the cassette after every answer, so it holds part of a run.
        # A rejected request includes a spent gateway budget (task 7.4).
        print(
            f"corpus-sync: {error}; {EMBED_CASSETTE} holds a partial recording: restore it "
            f"with `git checkout -- {EMBED_CASSETTE}` or record again",
            file=sys.stderr,
        )
        return 3
    size = EMBED_CASSETTE.stat().st_size
    print(
        f"corpus-sync: recorded {texts} chunk texts in {requests} requests to {EMBED_CASSETTE} "
        f"({size:,} bytes)"
    )
    return 0


async def _seed_parameters(clock: Clock) -> SeedOutcome:
    engine = create_engine(get_settings())
    try:
        return await seed_parameters(
            create_session_factory(engine), load_seed(), actor=ACTOR, clock=clock
        )
    finally:
        await engine.dispose()


def _parameters_main(clock: Clock) -> int:
    try:
        outcome = asyncio.run(_seed_parameters(clock))
    except ParameterSeedError as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 5
    counts = outcome.counts
    print(
        f"corpus-sync: parameters: {counts['parameters_new']} new, "
        f"{counts['parameters_updated']} updated, {counts['parameters_same']} unchanged"
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="corpus-sync", description="Sync the corpus acts into the database (task 5.7)."
    )
    parser.add_argument(
        "--fixtures", action="store_true", help="read the recorded fixtures instead of Finlex"
    )
    parser.add_argument(
        "--statute", action="append", choices=sorted(STATUTES), help="repeatable; default: all"
    )
    parser.add_argument(
        "--language",
        choices=[language.value for language in Language],
        help="write one language only (both are read for the Finnish-Swedish check)",
    )
    parser.add_argument(
        "--report", action="store_true", help="also write evals/reports/corpus-sync-<date>.md"
    )
    parser.add_argument(
        "--reembed",
        action="store_true",
        help="embed every chunk again (a new model behind the embed alias)",
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="give stored section versions the references and chunks they lack (task 5.15)",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="with --fixtures: record the embedding cassette live; writes no database",
    )
    parser.add_argument(
        "--parameters",
        action="store_true",
        help="seed corpus/parameters.yaml into a synced corpus instead of syncing (task 6.1)",
    )
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None, clock: Clock | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.parameters:
        sync_options = (args.fixtures, args.statute, args.language, args.report, args.reembed)
        if any(sync_options) or args.backfill or args.record:
            print("corpus-sync: --parameters takes no other option", file=sys.stderr)
            return 2
        return _parameters_main(clock or SystemClock())
    if args.record:
        if not args.fixtures or args.statute or args.language or args.reembed or args.backfill:
            print(
                "corpus-sync: --record takes --fixtures and records the whole fixture set; "
                "no --statute, --language, --reembed or --backfill",
                file=sys.stderr,
            )
            return 2
        return _record_main()
    clock = clock or SystemClock()
    statute_ids: list[StatuteId] = args.statute or list(STATUTES)
    languages = [Language(args.language)] if args.language else list(Language)
    run_at = clock.now()
    try:
        synced, embedded = asyncio.run(
            _sync(
                statute_ids,
                languages,
                args.fixtures,
                clock,
                args.reembed,
                BACKFILL if args.backfill else (),
            )
        )
    except (FinlexConfigMissingError, LlmConfigMissingError) as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 2
    except IncompleteSyncError as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 1
    except CassetteMissError as error:
        print(
            f"corpus-sync: the statutes are written, but {error}. The fixture cassette answers "
            "a fresh sync of the whole fixture set only.",
            file=sys.stderr,
        )
        return 4
    source = "the recorded fixtures" if args.fixtures else "Finlex"
    report = render_report(synced, source=source, run_at=run_at, embedding=embedded)
    print(report, end="")
    if args.report:
        path = report_path(args.report_dir, run_at)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report, encoding="utf-8")
        print(f"corpus-sync: report written to {path}", file=sys.stderr)
    if embedded.unavailable is not None:
        then = (
            "rerun with --reembed to finish the new vectors"
            if embedded.reembed
            else "the next run fills them"
        )
        print(
            f"corpus-sync: chunks left without a new vector ({embedded.unavailable}); {then}",
            file=sys.stderr,
        )
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
