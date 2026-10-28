"""The corpus sync (`corpus.ingest`, task 5.7): the recorded fixtures through `ingest_statute`
into the test database and an in-memory snapshot store. A fixture edited for a test carries the
word TEST in its changed text."""

from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_history import FLAGGED, LANGUAGE_DIFFERENCES

from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.embed_chunks import EmbedOutcome
from raindeer.corpus import __main__ as corpus_cli
from raindeer.corpus.__main__ import _parser, main, report_path
from raindeer.corpus.akn import AknParseError
from raindeer.corpus.finlex import FinlexNotFoundError, ListedVersion
from raindeer.corpus.ingest import (
    FixtureSource,
    IncompleteSyncError,
    StatuteSync,
    render_report,
    sync_statute,
)
from raindeer.corpus.snapshots import InMemoryCorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.db.models import Base
from raindeer.domain.corpus import Language, StatuteId
from raindeer.domain.ids import new_id
from raindeer.evals.corpus_fixtures import read_manifest
from raindeer.llm.replay import CassetteMissError

NOW = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
ACTOR = Actor.system("corpus-sync")
CORPUS_TABLES = (
    "legal_documents",
    "legal_versions",
    "legal_sections",
    "section_versions",
    "section_version_sources",
    "section_refs",
    "chunks",
)


class FixedClock:
    def now(self) -> datetime:
        return NOW


class EditedSource(FixtureSource):
    """The fixtures, with some versions withheld, edited or failing."""

    def __init__(
        self,
        *,
        withheld: Sequence[str] = (),
        edits: dict[str, tuple[bytes, bytes]] | None = None,
        broken: Sequence[str] = (),
        missing: Sequence[str] = (),
    ) -> None:
        super().__init__()
        self.withheld = set(withheld)
        self.edits = edits or {}
        self.broken = set(broken)
        self.missing = set(missing)

    async def list_versions(self, statute_id: StatuteId, language: Language) -> list[ListedVersion]:
        listed = await super().list_versions(statute_id, language)
        return [v for v in listed if f"{language}@{v.version}" not in self.withheld]

    async def fetch(self, statute_id: StatuteId, language: Language, version: str) -> bytes:
        name = f"{language}@{version}"
        if name in self.missing:
            raise FinlexNotFoundError(f"TEST {name} not served")
        if name in self.broken:
            return b"<TEST>not akoma ntoso</TEST>"
        data = await super().fetch(statute_id, language, version)
        if name in self.edits:
            old, new = self.edits[name]
            assert data.count(old) == 1
            data = data.replace(old, new)
        return data


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def count_rows(factory: async_sessionmaker[AsyncSession], table: str) -> int:
    async with factory() as session:
        statement = select(func.count()).select_from(Base.metadata.tables[table])
        return int((await session.execute(statement)).scalar_one())


async def corpus_rows(factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    return {table: await count_rows(factory, table) for table in CORPUS_TABLES}


async def sync(
    factory: async_sessionmaker[AsyncSession],
    statute_id: str,
    source: FixtureSource | None = None,
    snapshots: InMemoryCorpusSnapshotStore | None = None,
    languages: Sequence[Language] = tuple(Language),
) -> StatuteSync:
    return await sync_statute(
        statute_id,
        languages=languages,
        source=source or FixtureSource(),
        snapshots=snapshots or InMemoryCorpusSnapshotStore(),
        session_factory=factory,
        actor=ACTOR,
        clock=FixedClock(),
    )


def expected_flags(statute_id: str, language: Language) -> set[str]:
    """5.4's flagged wordings with rule A (`FLAGGED`), plus both sides of rule B."""
    flagged = set(FLAGGED.get((statute_id, language), ([], []))[0])
    side = 0 if language is Language.FIN else 1
    for difference in LANGUAGE_DIFFERENCES.get(statute_id, []):
        key = difference.split(" ")[0]
        acts = difference.split(": ")[1].split(" / ")
        flagged.add(f"{key} {acts[side]}")
    return flagged


async def test_every_fixture_syncs_once_and_a_second_run_writes_only_events(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    snapshots = InMemoryCorpusSnapshotStore()
    manifest = read_manifest()["statutes"]
    first = [await sync(session_factory, s, snapshots=snapshots) for s in STATUTES]

    recorded = sum(len(manifest[s][lang]["versions"]) for s in STATUTES for lang in manifest[s])
    assert len(snapshots.objects) == recorded
    rows = await corpus_rows(session_factory)
    assert rows["legal_documents"] == len(STATUTES)
    assert rows["legal_versions"] == recorded
    for synced in first:
        for result in synced.languages:
            assert result.outcome is not None
            counts = result.outcome.counts
            assert counts["versions_new"] == result.listed
            wordings = len(result.history.wordings)
            assert counts["section_versions_new"] == wordings
            assert counts["section_versions_changed"] == counts["section_versions_superseded"] == 0
            flagged = {f"{w.id.key} {w.id.original_version}" for w in result.flagged}
            assert flagged == expected_flags(synced.statute_id, result.language)
    assert rows["section_versions"] == sum(
        len(r.history.wordings) for s in first for r in s.languages
    )
    # The stored rows carry the history's flags and supersessions, copies included.
    async with session_factory() as session:
        versions = Base.metadata.tables["section_versions"]
        statement = select(
            func.count().filter(versions.c.validity_uncertain),
            func.count().filter(versions.c.superseded_at.is_not(None)),
        )
        stored = (await session.execute(statement)).one()
    histories = [r.history for synced in first for r in synced.languages]
    assert tuple(stored) == (
        sum(len(h.flagged()) for h in histories),
        sum(w.superseded_by is not None for h in histories for w in h.wordings),
    )
    assert tuple(stored) == (47, 85)
    # The references stage's rows: every target of every wording (task 5.8's pinned counts).
    refs_new = sum(r.outcome.counts["refs_new"] for s in first for r in s.languages if r.outcome)
    assert rows["section_refs"] == refs_new == 925 + 852

    events = await count_rows(session_factory, "corpus_events")
    second = [await sync(session_factory, s, snapshots=snapshots) for s in STATUTES]
    assert await corpus_rows(session_factory) == rows
    assert await count_rows(session_factory, "corpus_events") == events + 2 * len(STATUTES)
    for synced in second:
        for result in synced.languages:
            assert result.outcome is not None
            assert set(result.outcome.counts.values()) == {0}
    assert len(snapshots.objects) == recorded


async def test_a_changed_section_text_adds_one_wording_and_supersedes_one(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    rows = await corpus_rows(session_factory)
    edited = EditedSource(
        edits={
            "fin@20260211": (
                b"asioinnin sujuvuutta",
                b"asioinnin TEST-sujuvuutta",
            )
        }
    )
    synced = await sync(session_factory, "13/2003", edited)
    fin, swe = synced.languages
    assert fin.outcome is not None and swe.outcome is not None
    counts = fin.outcome.counts
    assert (counts["versions_new"], counts["section_versions_new"]) == (1, 1)
    assert (counts["section_versions_superseded"], counts["section_versions_changed"]) == (1, 0)
    assert [w.key for w in fin.outcome.new] == ["1"]
    assert [c.id.key for c in fin.outcome.superseded] == ["1"]
    assert set(swe.outcome.counts.values()) == {0}
    after = await corpus_rows(session_factory)
    assert after["section_versions"] == rows["section_versions"] + 1
    assert after["legal_versions"] == rows["legal_versions"] + 1


async def test_a_new_amending_version_closes_the_earlier_wordings_valid_to(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # 211/2026 amends 13/2003 § 4 (task 5.4's fixtures): without it, § 4's 2019 wording is open.
    withheld = EditedSource(withheld=["fin@20260211", "swe@20260211"])
    first = await sync(session_factory, "13/2003", withheld)
    open_wordings = {
        w.id for w in first.languages[0].history.of("4") if w.valid_to is None and not w.temporary
    }
    synced = await sync(session_factory, "13/2003")
    outcome = synced.languages[0].outcome
    assert outcome is not None
    closed = [c for c in outcome.changed if c.id in open_wordings]
    assert closed
    assert all(c.before.valid_to is None and c.after.valid_to is not None for c in closed)
    assert outcome.counts["versions_new"] == 1


async def test_one_language_is_written_and_both_are_read(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    synced = await sync(session_factory, "434/2003", languages=[Language.FIN])
    fin, swe = synced.languages
    assert fin.outcome is not None
    assert swe.outcome is None
    # Rule B flags the Finnish §§ 29, 53 and 54 from the Swedish history.
    assert {"29 original", "53 original", "54 original"} <= {
        f"{w.id.key} {w.id.original_version}" for w in fin.flagged
    }
    async with session_factory() as session:
        statement = select(func.count()).where(
            Base.metadata.tables["legal_versions"].c.language == "swe"
        )
        assert (await session.execute(statement)).scalar_one() == 0


async def test_a_version_finlex_does_not_serve_stops_the_statute(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    rows = await corpus_rows(session_factory)
    events = await count_rows(session_factory, "corpus_events")
    with pytest.raises(IncompleteSyncError, match="swe@20190307 is listed but not served"):
        await sync(session_factory, "13/2003", EditedSource(missing=["swe@20190307"]))
    # Nothing superseded or rewritten for the missing version's wordings, no event.
    assert await corpus_rows(session_factory) == rows
    assert await count_rows(session_factory, "corpus_events") == events


async def test_the_xml_is_stored_before_it_is_parsed(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    snapshots = InMemoryCorpusSnapshotStore()
    source = EditedSource(broken=["fin@20260211"])
    with pytest.raises(AknParseError):
        await sync(session_factory, "13/2003", source, snapshots)
    assert any(data.startswith(b"<TEST>") for data in snapshots.objects.values())
    assert set((await corpus_rows(session_factory)).values()) == {0}


async def test_the_report_lists_counts_flags_disagreements_and_differences(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    synced = await sync(session_factory, "731/2001")
    report = render_report([synced], source="the recorded fixtures", run_at=NOW)
    assert report.startswith("# Corpus sync\n")
    fin = synced.languages[0]
    assert fin.outcome is not None
    new = fin.outcome.counts["section_versions_new"]
    assert f"| 731/2001 | fin | {fin.listed} | {fin.listed} | {new} |" in report
    assert "- Disagreement (shown_before_in_force): @20210425 § 22 on" in report
    assert (
        "- Finnish and Swedish differ from 2008-01-01: § 5, fin original (newest act original), "
        "swe original (newest act 20071342)"
    ) in report
    assert "- Flagged: § 5 original 2002-01-01 to 2016-01-01" in report
    # A second run lists the same state with zero counts.
    again = render_report([await sync(session_factory, "731/2001")], source="x", run_at=NOW)
    assert f"| 731/2001 | fin | {fin.listed} | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 1 | 0 | 1 |" in again
    chunks = fin.outcome.counts["chunks_new"]
    assert f"| 731/2001 | fin | {fin.listed} | {fin.listed} | {new} | 0 | 0 |" in report
    assert chunks >= new


def test_the_report_gives_the_embedding_counts_and_why_vectors_are_missing() -> None:
    outcome = EmbedOutcome(
        event_id=new_id(),
        counts={
            "chunks_pending": 10,
            "chunks_copied": 1,
            "chunks_embedded": 4,
            "embed_requests": 1,
            "chunks_left": 5,
        },
        unavailable="TEST gateway down",
    )

    report = render_report([], source="x", run_at=NOW, embedding=outcome)

    assert (
        "Embeddings: 10 chunks waited for a vector; 4 embedded in 1 request(s), 1 copied, "
        "5 left without a vector (model unavailable: TEST gateway down)."
    ) in report
    assert "Embeddings: not run" in render_report([], source="x", run_at=NOW)


def test_fixture_versions_are_fetched_on_the_manifests_date() -> None:
    fetched_on = read_manifest()["statutes"]["13/2003"]["fin"]["fetched_on"]
    at = FixtureSource().fetched_at("13/2003", Language.FIN)
    assert (at.date(), at.tzinfo) == (date.fromisoformat(fetched_on), UTC)


def test_the_report_is_named_by_the_helsinki_date(tmp_path: Path) -> None:
    late = datetime(2026, 10, 27, 22, 30, tzinfo=UTC)
    assert report_path(tmp_path, late) == tmp_path / "corpus-sync-2026-10-28.md"


def test_the_cli_takes_the_tasks_options() -> None:
    args = _parser().parse_args(
        ["--fixtures", "--statute", "938/2014", "--language", "fin", "--report", "--reembed"]
    )
    assert (args.fixtures, args.statute, args.language, args.report, args.reembed) == (
        True,
        ["938/2014"],
        "fin",
        True,
        True,
    )
    assert _parser().parse_args(["--fixtures", "--record"]).record


@pytest.mark.parametrize(
    "argv",
    [
        ["--record"],
        ["--fixtures", "--record", "--statute", "938/2014"],
        ["--fixtures", "--record", "--language", "fin"],
        ["--fixtures", "--record", "--reembed"],
    ],
)
def test_recording_takes_the_whole_fixture_set_only(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    # Before any setting is read or anything opened.
    assert main(argv) == 2
    assert "--record" in capsys.readouterr().err


def embed_outcome(*, unavailable: str | None = None, reembed: bool = False) -> EmbedOutcome:
    left = 0 if unavailable is None else 5
    return EmbedOutcome(
        event_id=new_id(),
        counts={
            "chunks_pending": 5,
            "chunks_copied": 0,
            "chunks_embedded": 5 - left,
            "embed_requests": 0 if left else 1,
            "chunks_left": left,
        },
        unavailable=unavailable,
        reembed=reembed,
    )


@pytest.mark.parametrize(
    ("outcome", "code", "message"),
    [
        (embed_outcome(), 0, None),
        (embed_outcome(unavailable="TEST down"), 3, "the next run fills them"),
        (embed_outcome(unavailable="TEST down", reembed=True), 3, "rerun with --reembed"),
    ],
)
def test_the_exit_code_says_whether_every_chunk_has_a_vector(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    outcome: EmbedOutcome,
    code: int,
    message: str | None,
) -> None:
    async def synced(*args: object) -> tuple[list[StatuteSync], EmbedOutcome]:
        return [], outcome

    monkeypatch.setattr(corpus_cli, "_sync", synced)

    assert corpus_cli.main(["--fixtures"]) == code
    err = capsys.readouterr().err
    assert (message in err) if message else err == ""


def test_a_fixture_cassette_miss_exits_with_4_and_says_why(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def missed(*args: object) -> tuple[list[StatuteSync], EmbedOutcome]:
        raise CassetteMissError(
            Path("TEST.json.gz"),
            "0" * 64,
            method="POST",
            path="/v1/embeddings",
            reason="no recorded answer",
            hint="TEST hint",
        )

    monkeypatch.setattr(corpus_cli, "_sync", missed)

    assert corpus_cli.main(["--fixtures", "--statute", "938/2014"]) == 4
    err = capsys.readouterr().err
    assert "whole fixture set" in err and "0" * 64 in err


def test_a_reembed_cut_short_says_to_rerun_it_in_the_report() -> None:
    report = render_report(
        [], source="x", run_at=NOW, embedding=embed_outcome(unavailable="TEST down", reembed=True)
    )
    assert "rerun with --reembed" in report
