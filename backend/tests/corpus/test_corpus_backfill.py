"""The stage backfill (`backfill_stages`, task 5.15): section versions stored without the
references (5.8) or chunks (5.9) stages get the rows a fresh sync writes, from the history the
sync builds; a second backfill writes nothing. A fixture edited for a test carries the word TEST
in its changed text."""

import hashlib
import inspect
from collections import Counter
from collections.abc import AsyncIterator, Collection, Sequence
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from fakes import FakeEmbedder
from sqlalchemy import Text, cast, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_embed_replay import client, stored_chunks
from test_corpus_ingest import EditedSource, corpus_rows, count_rows, embed_outcome

from corpus_support import amendment, parsed_section, parsed_version
from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.backfill_stages import (
    BackfillStage,
    backfill_stages,
)
from raindeer.commands.corpus.embed_chunks import embed_chunks
from raindeer.commands.corpus.ingest_statute import (
    CorpusActorError,
    FetchedVersion,
    IngestStatute,
    NewWording,
    Stage,
    StageRows,
)
from raindeer.corpus import __main__ as corpus_cli
from raindeer.corpus import ingest_chunks, ingest_refs
from raindeer.corpus.__main__ import EMBED_CASSETTE, _parser, main
from raindeer.corpus.history import build_history
from raindeer.corpus.ingest import (
    BACKFILL,
    STAGES,
    FixtureSource,
    StatuteSync,
    render_report,
    sync_statute,
)
from raindeer.corpus.snapshots import InMemoryCorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.db.models import Base
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, RefKind, SectionRef
from raindeer.domain.ids import new_id
from raindeer.llm.replay import ReplayTransport

SYNCED_AT = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
NOW = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)
ACTOR = Actor.system("corpus-sync")
# Every table but the events, children first, to empty the corpus between two syncs.
CORPUS_TABLES = (
    "chunks",
    "section_refs",
    "section_version_sources",
    "section_versions",
    "legal_sections",
    "legal_versions",
    "legal_documents",
)
_documents = Base.metadata.tables["legal_documents"]
_sections = Base.metadata.tables["legal_sections"]
_section_versions = Base.metadata.tables["section_versions"]
_refs = Base.metadata.tables["section_refs"]
_chunks = Base.metadata.tables["chunks"]


class FixedClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def now(self) -> datetime:
        return self.value


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def sync(
    factory: async_sessionmaker[AsyncSession],
    statute_id: str,
    *,
    stages: Sequence[Stage] = STAGES,
    backfill: Sequence[BackfillStage] = (),
    source: FixtureSource | None = None,
    at: datetime = SYNCED_AT,
) -> StatuteSync:
    return await sync_statute(
        statute_id,
        languages=tuple(Language),
        source=source or FixtureSource(),
        snapshots=InMemoryCorpusSnapshotStore(),
        session_factory=factory,
        actor=ACTOR,
        clock=FixedClock(at),
        stages=stages,
        backfill=backfill,
    )


def backfilled(synced: Sequence[StatuteSync]) -> list[dict[str, int]]:
    counts: list[dict[str, int]] = []
    for statute in synced:
        for result in statute.languages:
            assert result.backfilled is not None
            counts.append(dict(result.backfilled.counts))
    return counts


def total(counts: Sequence[dict[str, int]], key: str) -> int:
    return sum(each[key] for each in counts)


def _identity() -> tuple[Any, ...]:
    """A section version's identity across databases: statute, language, key, wording."""
    return (
        _documents.c.statute_id,
        _section_versions.c.language,
        _sections.c.section_key,
        _section_versions.c.original_version,
        _section_versions.c.content_hash,
    )


def _joined(table: Any, column: Any) -> Any:
    return (
        table.join(_section_versions, _section_versions.c.id == column)
        .join(_sections, _sections.c.id == _section_versions.c.section_id)
        .join(_documents, _documents.c.id == _sections.c.document_id)
    )


async def stage_rows(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[Counter[Any], Counter[Any]]:
    """Every reference and chunk by its section version's identity, without ids or times."""
    refs = select(
        *_identity(),
        _refs.c.target_statute_id,
        _refs.c.target_section_key,
        _refs.c.target_subsection,
        _refs.c.kind,
        _refs.c.in_corpus,
    ).select_from(_joined(_refs, _refs.c.from_section_version_id))
    chunks = select(
        *_identity(),
        _chunks.c.ordinal,
        _chunks.c.language,
        _chunks.c.text,
        _chunks.c.content_hash,
        _chunks.c.chunk_format,
    ).select_from(_joined(_chunks, _chunks.c.section_version_id))
    async with factory() as session:
        return (
            Counter(tuple(row) for row in await session.execute(refs)),
            Counter(tuple(row) for row in await session.execute(chunks)),
        )


async def created_at_values(factory: async_sessionmaker[AsyncSession], table: Any) -> set[datetime]:
    async with factory() as session:
        return set((await session.execute(select(table.c.created_at).distinct())).scalars())


async def empty_the_corpus(factory: async_sessionmaker[AsyncSession]) -> None:
    async with factory() as session, session.begin():
        for table in CORPUS_TABLES:
            await session.execute(text(f"DELETE FROM {table}"))


async def test_a_corpus_synced_without_stages_gets_every_row_a_fresh_sync_writes(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    for statute_id in STATUTES:
        await sync(session_factory, statute_id, stages=())
    rows = await corpus_rows(session_factory)
    assert (rows["section_versions"], rows["section_refs"], rows["chunks"]) == (1187, 0, 0)
    events = await count_rows(session_factory, "corpus_events")

    synced = [
        await sync(session_factory, s, stages=(), backfill=BACKFILL, at=NOW) for s in STATUTES
    ]

    counts = backfilled(synced)
    assert len(counts) == 2 * len(STATUTES)
    assert (total(counts, "refs_new"), total(counts, "chunks_new")) == (925 + 852, 1188)
    assert total(counts, "section_versions_stored") == 1187
    assert total(counts, "chunks_section_versions") == 1187
    assert total(counts, "refs_section_versions") == 1187
    assert total(counts, "section_versions_not_in_history") == 0
    # One ingest and one backfill event per statute and language.
    assert await count_rows(session_factory, "corpus_events") == events + 4 * len(STATUTES)
    # The rows carry the backfill's time, not their section version's.
    assert await created_at_values(session_factory, _refs) == {NOW}
    assert await created_at_values(session_factory, _chunks) == {NOW}
    backfill = await stage_rows(session_factory)

    await empty_the_corpus(session_factory)
    for statute_id in STATUTES:
        await sync(session_factory, statute_id)
    assert await stage_rows(session_factory) == backfill


async def test_a_second_backfill_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "938/2014", stages=())
    await sync(session_factory, "938/2014", stages=(), backfill=BACKFILL, at=NOW)
    rows = await corpus_rows(session_factory)
    events = await count_rows(session_factory, "corpus_events")

    again = await sync(session_factory, "938/2014", stages=(), backfill=BACKFILL, at=NOW)

    assert await corpus_rows(session_factory) == rows
    assert await count_rows(session_factory, "corpus_events") == events + 4
    for counts in backfilled([again]):
        assert counts["refs_new"] == counts["chunks_new"] == counts["chunks_section_versions"] == 0
        # Wordings that cite nothing have no rows to tell them apart: parsed again, no rows.
        assert counts["refs_section_versions"] < counts["section_versions_stored"]


async def test_a_backfill_after_a_full_sync_writes_no_rows(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    rows = await corpus_rows(session_factory)

    synced = await sync(session_factory, "13/2003", backfill=BACKFILL, at=NOW)

    assert await corpus_rows(session_factory) == rows
    for counts in backfilled([synced]):
        assert counts["refs_new"] == counts["chunks_new"] == 0


async def test_only_the_stage_without_rows_runs(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "938/2014", stages=(ingest_refs.stage,))
    refs = await count_rows(session_factory, "section_refs")
    wordings = await count_rows(session_factory, "section_versions")

    synced = await sync(session_factory, "938/2014", stages=(), backfill=BACKFILL, at=NOW)

    counts = backfilled([synced])
    assert total(counts, "refs_new") == 0
    assert total(counts, "chunks_section_versions") == wordings
    assert await count_rows(session_factory, "section_refs") == refs
    assert await count_rows(session_factory, "chunks") == total(counts, "chunks_new") >= wordings


def older_chunk_format(name: str) -> Stage:
    """The chunks stage, writing its rows under another format."""

    async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
        rows = await ingest_chunks.stage(command, new)
        return StageRows(chunks=tuple(c.evolve(chunk_format=name) for c in rows.chunks))

    return stage


async def test_a_new_chunk_format_is_written_next_to_the_older_one(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "150/1930", stages=(older_chunk_format("corpus_chunk/v0"),))
    older = await count_rows(session_factory, "chunks")

    await sync(session_factory, "150/1930", stages=(), backfill=BACKFILL, at=NOW)

    current = ingest_chunks.format_id(ingest_chunks.chunk_format())
    async with session_factory() as session:
        statement = select(_chunks.c.chunk_format, _chunks.c.section_version_id)
        stored = (await session.execute(statement)).all()
    by_format = Counter(row.chunk_format for row in stored)
    assert by_format == {"corpus_chunk/v0": older, current: older}
    wordings = await count_rows(session_factory, "section_versions")
    assert len({row.section_version_id for row in stored if row.chunk_format == current}) == (
        wordings
    )


async def test_a_stored_wording_no_version_shows_is_counted_and_left(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    edited = EditedSource(
        edits={"fin@20260211": (b"asioinnin sujuvuutta", b"asioinnin TEST-sujuvuutta")}
    )
    await sync(session_factory, "13/2003", stages=(), source=edited)
    # The plain fixtures supersede the TEST wording: no current version shows it.
    synced = await sync(session_factory, "13/2003", stages=(), backfill=BACKFILL, at=NOW)

    fin, swe = backfilled([synced])
    assert fin["section_versions_not_in_history"] == 1
    assert swe["section_versions_not_in_history"] == 0
    assert fin["chunks_section_versions"] == fin["section_versions_stored"] - 1
    async with session_factory() as session:
        statement = (
            select(_chunks.c.id)
            .join(_section_versions, _section_versions.c.id == _chunks.c.section_version_id)
            .where(cast(_section_versions.c.subsections, Text).contains("TEST-"))
        )
        assert (await session.execute(statement)).first() is None


async def test_a_failing_write_rolls_back_the_statute_and_language(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "150/1930", stages=())
    rows = await corpus_rows(session_factory)
    events = await count_rows(session_factory, "corpus_events")

    # The chunks go in first, then a ref to no section version fails.
    async def dangling(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
        return StageRows(
            refs=(
                SectionRef(
                    id=new_id(),
                    created_at=NOW,
                    updated_at=NOW,
                    from_section_version_id=new_id(),
                    target_statute_id=command.statute_id,
                    target_section_key=None,
                    target_subsection=None,
                    kind=RefKind.SAME_ACT,
                    in_corpus=True,
                ),
            )
        )

    async def nothing(corpus: CorpusRepository, ids: Collection[UUID]) -> set[UUID]:
        return set()

    stages = (*BACKFILL[1:], BackfillStage("dangling", dangling, nothing))
    with pytest.raises(IntegrityError):
        await sync(session_factory, "150/1930", stages=(), backfill=stages, at=NOW)

    assert await corpus_rows(session_factory) == rows
    # The sync's own ingest events stay; the backfill wrote none.
    assert await count_rows(session_factory, "corpus_events") == events + 1


def hand_built_command() -> IngestStatute:
    parsed = parsed_version(
        "20160100", [parsed_section()], [amendment("20160100", date(2016, 7, 1))]
    )
    digest = hashlib.sha256(b"TEST 20160100").hexdigest()
    return IngestStatute(
        statute_id="938/2014",
        language=Language.FIN,
        versions=(
            FetchedVersion(
                version_number=parsed.version_number,
                date_consolidated=None,
                source_hash=digest,
                snapshot_key=f"finlex/2014/938/fin@20160100/{digest}.xml",
                fetched_at=SYNCED_AT,
            ),
        ),
        history=build_history([parsed]),
    )


async def test_a_statute_not_stored_backfills_nothing_and_writes_an_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    events = await count_rows(session_factory, "corpus_events")

    outcome = await backfill_stages(
        session_factory, hand_built_command(), actor=ACTOR, stages=BACKFILL, clock=FixedClock(NOW)
    )

    assert set(outcome.counts.values()) == {0}
    assert await count_rows(session_factory, "corpus_events") == events + 1
    async with session_factory() as session:
        event = await CorpusRepository(session).get_event(outcome.event_id)
    assert event is not None
    assert (event.command, event.actor_id, dict(event.result)) == (
        "backfill_stages",
        "corpus-sync",
        dict(outcome.counts),
    )


@pytest.mark.parametrize("actor", [Actor.agent("explainer"), Actor.user(new_id())])
async def test_only_a_system_job_backfills(
    session_factory: async_sessionmaker[AsyncSession], actor: Actor
) -> None:
    await sync(session_factory, "150/1930", stages=())
    rows = await corpus_rows(session_factory)
    events = await count_rows(session_factory, "corpus_events")

    with pytest.raises(CorpusActorError):
        await backfill_stages(session_factory, hand_built_command(), actor=actor, stages=BACKFILL)

    assert await corpus_rows(session_factory) == rows
    assert await count_rows(session_factory, "corpus_events") == events


async def test_the_backfilled_chunks_are_embedded_afterwards(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003", stages=())
    await sync(session_factory, "13/2003", stages=(), backfill=BACKFILL, at=NOW)

    outcome = await embed_chunks(
        session_factory,
        FakeEmbedder(),
        actor=ACTOR,
        text_format=ingest_chunks.chunk_format(),
        clock=FixedClock(NOW),
    )

    chunks = await stored_chunks(session_factory)
    assert outcome.counts["chunks_left"] == 0
    assert chunks and all(chunk.embedding is not None for chunk in chunks)


async def test_the_committed_cassette_embeds_a_backfilled_fixture_corpus(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # The dev database was synced from the fixtures without the stages: after a backfill its
    # chunks are the ones the cassette was recorded for, so `--fixtures --backfill` needs no
    # live model.
    for statute_id in STATUTES:
        await sync(session_factory, statute_id, stages=())
    for statute_id in STATUTES:
        await sync(session_factory, statute_id, stages=(), backfill=BACKFILL, at=NOW)

    async with client(ReplayTransport("replay", EMBED_CASSETTE)) as llm:
        outcome = await embed_chunks(
            session_factory,
            llm,
            actor=ACTOR,
            text_format=ingest_chunks.chunk_format(),
            clock=FixedClock(NOW),
        )

    assert (outcome.counts["chunks_embedded"], outcome.counts["embed_requests"]) == (1188, 37)
    assert outcome.counts["chunks_left"] == 0


def test_the_report_has_no_backfill_table_without_a_backfill() -> None:
    assert "Backfill:" not in render_report([], source="x", run_at=NOW)


async def test_the_report_lists_the_backfill_per_statute_and_language(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "150/1930", stages=())
    synced = await sync(session_factory, "150/1930", stages=(), backfill=BACKFILL, at=NOW)

    report = render_report([synced], source="the recorded fixtures", run_at=NOW)

    fin = backfilled([synced])[0]
    assert "Backfill:" in report
    assert (
        f"| 150/1930 | fin | {fin['section_versions_stored']} | 0 | "
        f"{fin['refs_section_versions']} | {fin['refs_new']} | "
        f"{fin['chunks_section_versions']} | {fin['chunks_new']} |"
    ) in report


def test_the_cli_takes_backfill() -> None:
    assert _parser().parse_args(["--fixtures", "--backfill"]).backfill
    assert not _parser().parse_args(["--fixtures"]).backfill


def test_recording_takes_no_backfill(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--fixtures", "--record", "--backfill"]) == 2
    assert "--backfill" in capsys.readouterr().err


@pytest.mark.parametrize(("argv", "expected"), [(["--backfill"], BACKFILL), ([], ())])
def test_the_cli_hands_the_backfill_stages_to_the_sync(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], expected: tuple[BackfillStage, ...]
) -> None:
    seen: list[Sequence[BackfillStage]] = []
    real_sync = corpus_cli._sync

    async def synced(*args: Any) -> tuple[list[StatuteSync], Any]:
        seen.append(inspect.signature(real_sync).bind(*args).arguments["backfill"])
        return [], embed_outcome()

    monkeypatch.setattr(corpus_cli, "_sync", synced)

    assert corpus_cli.main(["--fixtures", *argv]) == 0
    assert tuple(seen[0]) == expected
