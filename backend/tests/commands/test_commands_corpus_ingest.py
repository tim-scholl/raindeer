"""`ingest_statute` (task 5.7, ADR-0020): the plan from stored rows and a history, and the
command's one transaction with its `corpus_events` row. Texts are hand-built and marked TEST."""

import hashlib
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from corpus_support import amendment, parsed_section, parsed_version
from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.ingest_statute import (
    CorpusActorError,
    FetchedVersion,
    IngestPlan,
    IngestStatute,
    NewWording,
    Stage,
    StageRows,
    Stored,
    ingest_statute,
    input_hash,
    plan_ingest,
)
from raindeer.corpus.akn import ParsedStatute
from raindeer.corpus.history import build_history
from raindeer.db.models import Base
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import Language, RefKind, SectionRef
from raindeer.domain.ids import new_id

NOW = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(days=1)
ACTOR = Actor.system("corpus-sync")
ACT_A = amendment("20160100", date(2016, 7, 1))
ACT_B = amendment("20170200", date(2018, 1, 1))
V1 = parsed_version("20160100", [parsed_section(), parsed_section("2")], [ACT_A])
V2 = parsed_version(
    "20170200",
    [parsed_section(text="TEST new", original_version="20170200"), parsed_section("2")],
    [ACT_A, ACT_B],
)


def fetched(parsed: ParsedStatute, salt: str = "") -> FetchedVersion:
    digest = hashlib.sha256(f"{parsed.version_number}{salt}".encode()).hexdigest()
    return FetchedVersion(
        version_number=parsed.version_number,
        date_consolidated=None,
        source_hash=digest,
        snapshot_key=f"finlex/2014/938/fin@{parsed.version_number}/{digest}.xml",
        fetched_at=NOW,
    )


def command(*versions: ParsedStatute, salt: str = "") -> IngestStatute:
    return IngestStatute(
        statute_id="938/2014",
        language=Language.FIN,
        versions=tuple(fetched(parsed, salt) for parsed in versions),
        history=build_history(versions),
    )


def stored_after(stored: Stored, plan: IngestPlan) -> Stored:
    """What the corpus holds once `plan` is written."""
    updated = {after.id: after for _, after in plan.updated}
    return Stored(
        document=plan.document,
        versions=(*stored.versions, *plan.versions),
        sections=(*stored.sections, *plan.sections),
        wordings=(
            *(updated.get(w.id, w) for w in stored.wordings),
            *(new.section_version for new in plan.new),
        ),
        sources=stored.sources | {(s.section_version_id, s.legal_version_id) for s in plan.sources},
    )


def ingested(*commands: tuple[IngestStatute, datetime]) -> tuple[Stored, IngestPlan]:
    """The store after each command in turn, and the last command's plan."""
    stored = Stored()
    plan: IngestPlan | None = None
    for each, now in commands:
        plan = plan_ingest(stored, each, now)
        stored = stored_after(stored, plan)
    assert plan is not None
    return stored, plan


def texts(plan: IngestPlan) -> list[str]:
    return [new.section_version.subsections[0] for new in plan.new]


# --- The plan ------------------------------------------------------------------------------------


def test_a_first_ingest_adds_every_row() -> None:
    plan = plan_ingest(Stored(), command(V1, V2), NOW)
    assert plan.add_document
    assert plan.document.statute_id == "938/2014"
    assert [v.version_number for v in plan.versions] == ["20160100", "20170200"]
    assert [s.section_key for s in plan.sections] == ["1", "2"]
    assert texts(plan) == ["TEST wording", "TEST new", "TEST wording"]
    # § 1's two wordings in one version each, § 2's in both.
    assert len(plan.sources) == 4
    first = plan.new[0].section_version
    assert (first.valid_from, first.valid_to) == (date(2015, 1, 1), date(2018, 1, 1))
    assert plan.updated == ()


def test_the_same_input_again_plans_nothing() -> None:
    _, plan = ingested((command(V1, V2), NOW), (command(V1, V2), LATER))
    assert not plan.add_document
    assert (plan.versions, plan.sections, plan.new, plan.updated, plan.sources) == (
        (),
        (),
        (),
        (),
        (),
    )


def test_a_new_amending_version_closes_the_earlier_wordings_valid_to() -> None:
    _, plan = ingested((command(V1), NOW), (command(V1, V2), LATER))
    assert texts(plan) == ["TEST new"]
    ((before, after),) = plan.updated
    assert (before.valid_to, after.valid_to) == (None, date(2018, 1, 1))
    assert after.updated_at == LATER
    changed, superseded = plan.changes()
    assert ([c.id.key for c in changed], superseded) == (["1"], ())
    # The new version is a source of § 2's stored wording too.
    assert {s.legal_version_id for s in plan.sources} == {plan.versions[0].id}
    assert len(plan.sources) == 2


def test_a_corrected_text_in_a_later_version_supersedes_the_earlier_one() -> None:
    # Same key, same act, same day: a Finlex text correction (ADR-0020 amendment).
    corrected = parsed_version("20170200", [parsed_section(text="TEST corrected")], [ACT_A, ACT_B])
    _, plan = ingested((command(V1), NOW), (command(V1, corrected), LATER))
    assert texts(plan) == ["TEST corrected"]
    ((before, after),) = plan.updated
    assert before.subsections == ("TEST wording",)
    assert (before.superseded_at, after.superseded_at) == (None, LATER)
    changed, superseded = plan.changes()
    assert (changed, [s.id.key for s in superseded]) == ((), ["1"])


def test_a_wording_no_version_shows_any_more_is_superseded() -> None:
    # Finlex republishes 20160100 with a corrected § 1: the stored wording isn't in any version.
    republished = parsed_version(
        "20160100", [parsed_section(text="TEST corrected"), parsed_section("2")], [ACT_A]
    )
    _, plan = ingested((command(V1), NOW), (command(republished, salt="again"), LATER))
    assert texts(plan) == ["TEST corrected"]
    assert len(plan.versions) == 1
    ((before, after),) = plan.updated
    assert (before.subsections, after.superseded_at) == (("TEST wording",), LATER)
    # Its validity stays as stored.
    assert (after.valid_from, after.valid_to) == (before.valid_from, before.valid_to)


def test_a_superseded_wording_shown_again_in_the_newest_version_is_served_again() -> None:
    corrected = parsed_version("20170200", [parsed_section(text="TEST corrected")], [ACT_A, ACT_B])
    back = parsed_version("20180300", [parsed_section()], [ACT_A, ACT_B])
    stored, _ = ingested((command(V1, corrected), NOW))
    plan = plan_ingest(stored, command(V1, corrected, back), LATER)
    restored = {before.subsections[0]: after for before, after in plan.updated}
    assert restored["TEST wording"].superseded_at is None
    assert restored["TEST corrected"].superseded_at == LATER


def test_a_wording_superseded_earlier_keeps_its_time() -> None:
    corrected = parsed_version("20170200", [parsed_section(text="TEST corrected")], [ACT_A, ACT_B])
    stored, _ = ingested((command(V1, corrected), NOW))
    flagged = command(V1, corrected)
    wordings = tuple(w.evolve(validity_uncertain=True) for w in flagged.history.wordings)
    flagged = flagged.evolve(history=flagged.history.evolve(wordings=wordings))
    plan = plan_ingest(stored, flagged, LATER)
    superseded = [after for _, after in plan.updated if after.superseded_at is not None]
    assert [after.superseded_at for after in superseded] == [NOW]
    changed, newly = plan.changes()
    # § 1's two wordings and § 2's.
    assert (len(changed), newly) == (3, ())
    assert all(c.after.validity_uncertain for c in changed)


def test_a_renamed_chapter_updates_the_stored_wordings_chapter_heading() -> None:
    # The chapter heading is context outside the content hash: the same wording, a new heading.
    stored, _ = ingested((command(V1), NOW))
    renamed = command(V1)
    wordings = tuple(w.evolve(chapter_heading="TEST chapter") for w in renamed.history.wordings)
    renamed = renamed.evolve(history=renamed.history.evolve(wordings=wordings))
    plan = plan_ingest(stored, renamed, LATER)
    assert plan.new == ()
    assert [after.chapter_heading for _, after in plan.updated] == ["TEST chapter"] * 2
    changed, _ = plan.changes()
    assert [(c.before.chapter_heading, c.after.chapter_heading) for c in changed] == [
        (None, "TEST chapter")
    ] * 2
    assert input_hash(renamed) != input_hash(command(V1))


def test_the_input_names_one_history_of_the_versions_given() -> None:
    history = build_history([V1])
    with pytest.raises(ValidationError, match="another statute or language"):
        IngestStatute(
            statute_id="938/2014", language=Language.SWE, versions=(fetched(V1),), history=history
        )
    with pytest.raises(ValidationError, match="cites versions not given"):
        IngestStatute(
            statute_id="938/2014", language=Language.FIN, versions=(fetched(V2),), history=history
        )
    with pytest.raises(ValidationError, match="given twice"):
        IngestStatute(
            statute_id="938/2014",
            language=Language.FIN,
            versions=(fetched(V1), fetched(V1, "again")),
            history=history,
        )


def test_the_input_hash_follows_the_input_not_its_order() -> None:
    assert input_hash(command(V1, V2)) == input_hash(command(V2, V1))
    assert input_hash(command(V1, V2)) != input_hash(command(V1, V2, salt="again"))
    assert input_hash(command(V1, V2)) != input_hash(command(V1))


# --- The command ---------------------------------------------------------------------------------


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self.value = now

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


async def count_rows(factory: async_sessionmaker[AsyncSession], table: str) -> int:
    async with factory() as session:
        statement = select(func.count()).select_from(Base.metadata.tables[table])
        return int((await session.execute(statement)).scalar_one())


CORPUS_TABLES = (
    "legal_documents",
    "legal_versions",
    "legal_sections",
    "section_versions",
    "section_version_sources",
    "section_refs",
)


async def snapshot(factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    return {table: await count_rows(factory, table) for table in CORPUS_TABLES}


async def test_an_ingest_writes_the_rows_and_one_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    outcome = await ingest_statute(
        session_factory, command(V1, V2), actor=ACTOR, clock=FixedClock(NOW)
    )
    assert dict(outcome.counts) == {
        "documents_new": 1,
        "versions_new": 2,
        "sections_new": 2,
        "section_versions_new": 3,
        "section_versions_changed": 0,
        "section_versions_superseded": 0,
        "sources_new": 4,
        "refs_new": 0,
        "chunks_new": 0,
    }
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        event = await corpus.get_event(outcome.event_id)
        assert event is not None
        assert (event.command, event.actor_kind, event.actor_id) == (
            "ingest_statute",
            ActorKind.SYSTEM,
            "corpus-sync",
        )
        assert (event.input_hash, dict(event.result)) == (
            input_hash(command(V1, V2)),
            dict(outcome.counts),
        )
        served = await corpus.section_version_in_force(
            "938/2014", "1", Language.FIN, date(2018, 1, 1)
        )
        assert served is not None
        assert served.subsections == ("TEST new",)
        assert len(await corpus.sources_of(served.id)) == 1


async def test_a_second_ingest_writes_only_an_event_with_zero_counts(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await ingest_statute(session_factory, command(V1, V2), actor=ACTOR, clock=FixedClock(NOW))
    before = await snapshot(session_factory)
    events = await count_rows(session_factory, "corpus_events")
    outcome = await ingest_statute(
        session_factory, command(V1, V2), actor=ACTOR, clock=FixedClock(LATER)
    )
    assert set(outcome.counts.values()) == {0}
    assert await snapshot(session_factory) == before
    assert await count_rows(session_factory, "corpus_events") == events + 1


async def test_a_new_version_updates_the_stored_wording(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await ingest_statute(session_factory, command(V1), actor=ACTOR, clock=FixedClock(NOW))
    outcome = await ingest_statute(
        session_factory, command(V1, V2), actor=ACTOR, clock=FixedClock(LATER)
    )
    assert [c.after.valid_to for c in outcome.changed] == [date(2018, 1, 1)]
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        old = await corpus.section_version_in_force("938/2014", "1", Language.FIN, date(2017, 1, 1))
        assert old is not None
        assert (old.subsections, old.valid_to, old.updated_at) == (
            ("TEST wording",),
            date(2018, 1, 1),
            LATER,
        )


def refs_stage(calls: list[tuple[NewWording, ...]]) -> Stage:
    async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
        calls.append(new)
        return StageRows(
            refs=tuple(
                SectionRef(
                    id=new_id(),
                    created_at=NOW,
                    updated_at=NOW,
                    from_section_version_id=wording.section_version.id,
                    target_statute_id=command.statute_id,
                    target_section_key="2",
                    target_subsection=None,
                    kind=RefKind.SAME_ACT,
                    in_corpus=True,
                )
                for wording in new
            )
        )

    return stage


async def test_stages_get_the_new_wordings_and_their_rows_are_written(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[tuple[NewWording, ...]] = []
    stage = refs_stage(calls)
    outcome = await ingest_statute(
        session_factory, command(V1), actor=ACTOR, stages=[stage], clock=FixedClock(NOW)
    )
    assert [len(new) for new in calls] == [2]
    assert outcome.counts["refs_new"] == 2
    assert await count_rows(session_factory, "section_refs") == 2
    await ingest_statute(
        session_factory, command(V1, V2), actor=ACTOR, stages=[stage], clock=FixedClock(LATER)
    )
    assert [[n.wording.subsections for n in new] for new in calls][1] == [("TEST new",)]


async def test_a_failing_write_rolls_back_every_row_and_the_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # The stage's ref points at no section version: its insert fails after the document,
    # versions, sections, section versions and sources went in.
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

    before = await snapshot(session_factory)
    events = await count_rows(session_factory, "corpus_events")
    with pytest.raises(IntegrityError):
        await ingest_statute(
            session_factory, command(V1), actor=ACTOR, stages=[dangling], clock=FixedClock(NOW)
        )
    assert await snapshot(session_factory) == before
    assert await count_rows(session_factory, "corpus_events") == events


@pytest.mark.parametrize("actor", [Actor.agent("explainer"), Actor.user(new_id())])
async def test_only_a_system_job_ingests(
    session_factory: async_sessionmaker[AsyncSession], actor: Actor
) -> None:
    before = await snapshot(session_factory)
    with pytest.raises(CorpusActorError):
        await ingest_statute(session_factory, command(V1), actor=actor, clock=FixedClock(NOW))
    assert await snapshot(session_factory) == before


async def test_a_failing_stage_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def failing(command: IngestStatute, new: Sequence[NewWording]) -> StageRows:
        raise RuntimeError("TEST stage failure")

    before = await snapshot(session_factory)
    events = await count_rows(session_factory, "corpus_events")
    with pytest.raises(RuntimeError, match="TEST stage failure"):
        await ingest_statute(
            session_factory, command(V1), actor=ACTOR, stages=[failing], clock=FixedClock(NOW)
        )
    assert await snapshot(session_factory) == before
    assert await count_rows(session_factory, "corpus_events") == events
