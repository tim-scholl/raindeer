"""`just corpus-sync`: sync the corpus acts from Finlex, or from the recorded fixtures (task 5.7).

Writes through `ingest_statute` into the database named by RAINDEER_DATABASE_URL and stores each
version's XML in the `corpus` bucket. Prints the run report; `--report` also writes it to
`evals/reports/corpus-sync-<date>.md`. Exit code 0 when every statute synced, 1 when Finlex
didn't serve a listed version (statutes synced before it stay written), 2 on a missing setting.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from raindeer.commands._framework.context import HELSINKI, Actor, Clock, SystemClock
from raindeer.config import get_settings
from raindeer.corpus.finlex import FinlexClient, FinlexConfigMissingError
from raindeer.corpus.ingest import (
    FinlexSource,
    FixtureSource,
    IncompleteSyncError,
    StatuteSync,
    VersionSource,
    render_report,
    sync_statute,
)
from raindeer.corpus.snapshots import S3CorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.domain.corpus import Language, StatuteId
from raindeer.domain.ids import new_id
from raindeer.evals.documents.paths import REPO_DIR

REPORTS_DIR: Final = REPO_DIR / "evals" / "reports"
ACTOR: Final = Actor.system("corpus-sync")


def report_path(reports_dir: Path, run_at: datetime) -> Path:
    return reports_dir / f"corpus-sync-{run_at.astimezone(HELSINKI).date()}.md"


async def _sync(
    statute_ids: Sequence[StatuteId],
    languages: Sequence[Language],
    fixtures: bool,
    clock: Clock,
) -> list[StatuteSync]:
    settings = get_settings()
    # First, so a missing user agent fails before anything opens.
    client = None if fixtures else FinlexClient.from_settings(settings)
    source: VersionSource = FixtureSource() if client is None else FinlexSource(client, clock)
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    snapshots = S3CorpusSnapshotStore.from_settings(settings)
    correlation_id = new_id()
    try:
        return [
            await sync_statute(
                statute_id,
                languages=languages,
                source=source,
                snapshots=snapshots,
                session_factory=session_factory,
                actor=ACTOR,
                clock=clock,
                correlation_id=correlation_id,
            )
            for statute_id in statute_ids
        ]
    finally:
        if client is not None:
            await client.aclose()
        snapshots.close()
        await engine.dispose()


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
    parser.add_argument("--report-dir", type=Path, default=REPORTS_DIR, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None, clock: Clock | None = None) -> int:
    args = _parser().parse_args(argv)
    clock = clock or SystemClock()
    statute_ids: list[StatuteId] = args.statute or list(STATUTES)
    languages = [Language(args.language)] if args.language else list(Language)
    run_at = clock.now()
    try:
        synced = asyncio.run(_sync(statute_ids, languages, args.fixtures, clock))
    except FinlexConfigMissingError as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 2
    except IncompleteSyncError as error:
        print(f"corpus-sync: {error}", file=sys.stderr)
        return 1
    source = "the recorded fixtures" if args.fixtures else "Finlex"
    report = render_report(synced, source=source, run_at=run_at)
    print(report, end="")
    if args.report:
        path = report_path(args.report_dir, run_at)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report, encoding="utf-8")
        print(f"corpus-sync: report written to {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
