"""Migration 0007 and the corpus repository: tables, generated `tsv`, append-only
`corpus_events`, the citation foreign key and point-in-time lookups (task 5.1, ADR-0020,
ADR-0021)."""

from array import array
from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from case_samples import make_citation, seed_owner
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, MultipleResultsFound
from sqlalchemy.ext.asyncio import AsyncSession

from corpus_support import SEEDED_AT, seed_document, seed_section_version
from raindeer.db.repositories import CitationRepository, NotFoundError
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import (
    EMBEDDING_DIMENSIONS,
    Chunk,
    CorpusEvent,
    CorpusParameterSource,
    Language,
    LegalVersion,
    Parameter,
    ParameterUnit,
    RefKind,
    SectionRef,
    SectionVersionSource,
)
from raindeer.domain.ids import new_id

CORPUS_TABLES = {
    "legal_documents",
    "legal_versions",
    "legal_sections",
    "section_versions",
    "section_version_sources",
    "section_refs",
    "chunks",
    "parameters",
    "corpus_events",
}
HASH = "b" * 64


def _schema(database_url: str) -> tuple[set[str], set[str], set[str]]:
    """Corpus tables, raindeer functions, and foreign keys on `citations`."""
    with psycopg.connect(database_url) as connection:
        tables = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
        functions = connection.execute(
            "SELECT proname FROM pg_proc WHERE proname LIKE 'raindeer_%'"
        ).fetchall()
        keys = connection.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid = 'citations'::regclass"
            " AND contype = 'f'"
        ).fetchall()
    return (
        {row[0] for row in tables} & CORPUS_TABLES,
        {row[0] for row in functions},
        {row[0] for row in keys},
    )


CITATION_KEY = "fk_citations_section_version_id_section_versions"


def test_corpus_migration_down_and_up(migrated_database: str, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "0006")
    try:
        tables, functions, keys = _schema(migrated_database)
    finally:
        command.upgrade(alembic_config, "head")

    assert tables == set()
    assert "raindeer_corpus_events_append_only" not in functions
    assert CITATION_KEY not in keys
    tables, functions, keys = _schema(migrated_database)
    assert tables == CORPUS_TABLES
    assert "raindeer_corpus_events_append_only" in functions
    assert CITATION_KEY in keys


def _insert_orphan_citation(database_url: str) -> tuple[str, str, str]:
    user_id, event_id, citation_id = str(new_id()), str(new_id()), str(new_id())
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO users (id, status, created_at, updated_at)"
            " VALUES (%s, 'active', now(), now())",
            (user_id,),
        )
        connection.execute(
            "INSERT INTO events (id, user_id, command, actor_kind, actor_id, correlation_id,"
            " result, created_at) VALUES (%s, %s, 'test', 'system', 'test', %s, '[]', now())",
            (event_id, user_id, str(new_id())),
        )
        connection.execute(
            "INSERT INTO citations (id, user_id, owner_type, owner_id, section_version_id,"
            " claim, status, created_at, updated_at, origin_event_id)"
            " VALUES (%s, %s, 'decision', %s, %s, '\\x00', 'verified', now(), now(), %s)",
            (citation_id, user_id, str(new_id()), str(new_id()), event_id),
        )
    return user_id, event_id, citation_id


def _delete_rows(database_url: str, user_id: str, event_id: str, citation_id: str) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute("DELETE FROM citations WHERE id = %s", (citation_id,))
        connection.execute("DELETE FROM events WHERE id = %s", (event_id,))
        connection.execute("DELETE FROM users WHERE id = %s", (user_id,))


def test_the_migration_refuses_a_citation_that_points_nowhere(
    migrated_database: str, alembic_config: Config
) -> None:
    # The corpus starts empty, so any stored citation points nowhere: stop rather than delete.
    command.downgrade(alembic_config, "0006")
    rows: tuple[str, str, str] | None = None
    try:
        rows = _insert_orphan_citation(migrated_database)
        with pytest.raises(RuntimeError, match=r"1 citation row.*section version"):
            command.upgrade(alembic_config, "head")
        tables, _, _ = _schema(migrated_database)
        assert tables == set()
    finally:
        if rows is not None:
            _delete_rows(migrated_database, *rows)
        command.upgrade(alembic_config, "head")


async def test_a_citation_cant_point_at_a_missing_section_version(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    citations = CitationRepository(session, owner.cipher)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await citations.add(make_citation(owner).evolve(section_version_id=new_id()))
    await citations.add(make_citation(owner))


async def _insert_chunk(session: AsyncSession, language: Language, body: str) -> object:
    version = await seed_section_version(session, language=language)
    chunk_id = new_id()
    await session.execute(
        text(
            "INSERT INTO chunks (id, section_version_id, ordinal, language, text, content_hash,"
            " chunk_format, created_at, updated_at)"
            " VALUES (:id, :sv, 0, :language, :text, :hash, 'corpus_chunk/v1', now(), now())"
        ),
        {"id": chunk_id, "sv": version.id, "language": language.value, "text": body, "hash": HASH},
    )
    return chunk_id


@pytest.mark.parametrize(
    ("language", "config", "body", "other"),
    [
        (Language.FIN, "finnish", "TEST Asumistuesta annetaan päätös hakemuksesta.", "swedish"),
        (Language.SWE, "swedish", "TEST Bostadsbidraget beviljas på ansökan.", "finnish"),
    ],
)
async def test_a_raw_chunk_insert_gets_its_tsv(
    session: AsyncSession, language: Language, config: str, body: str, other: str
) -> None:
    chunk_id = await _insert_chunk(session, language, body)

    row = (
        await session.execute(
            text(
                "SELECT tsv = to_tsvector(CAST(:config AS regconfig), text),"
                " tsv = to_tsvector(CAST(:other AS regconfig), text)"
                " FROM chunks WHERE id = :id"
            ),
            {"id": chunk_id, "config": config, "other": other},
        )
    ).one()

    assert row == (True, False)


async def test_tsv_cant_be_written(session: AsyncSession) -> None:
    chunk_id = await _insert_chunk(session, Language.FIN, "TEST teksti")

    with pytest.raises(DBAPIError, match="generated"):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE chunks SET tsv = to_tsvector('simple', 'x') WHERE id = :id"),
                {"id": chunk_id},
            )


def corpus_event() -> CorpusEvent:
    return CorpusEvent(
        id=new_id(),
        command="ingest_statute",
        actor_kind=ActorKind.SYSTEM,
        actor_id="corpus-sync",
        input_hash=HASH,
        result={"section_versions_added": 1},
        correlation_id=new_id(),
        created_at=SEEDED_AT,
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE corpus_events SET actor_id = 'someone'",
        "UPDATE corpus_events SET actor_id = 'someone' WHERE false",
        "DELETE FROM corpus_events",
        "DELETE FROM corpus_events WHERE false",
        "TRUNCATE corpus_events",
    ],
)
async def test_corpus_events_are_append_only(session: AsyncSession, statement: str) -> None:
    await CorpusRepository(session).add_event(corpus_event())

    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text(statement))


async def test_a_validity_period_is_never_empty_in_the_database(session: AsyncSession) -> None:
    version = await seed_section_version(session)

    with pytest.raises(IntegrityError, match="valid"):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE section_versions SET valid_to = valid_from WHERE id = :id"),
                {"id": version.id},
            )


async def test_a_wording_is_stored_once(session: AsyncSession) -> None:
    version = await seed_section_version(session)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await CorpusRepository(session).add_section_version(version.evolve(id=new_id()))


def legal_version(document_id: object, version_number: str = "20260632") -> LegalVersion:
    return LegalVersion(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        document_id=document_id,
        language=Language.FIN,
        version_number=version_number,
        date_consolidated=date(2026, 6, 26),
        source_hash=HASH,
        snapshot_key=f"finlex/2014/938/fin@{version_number}/{HASH}.xml",
        fetched_at=SEEDED_AT,
    )


async def test_a_fetched_version_is_stored_once(session: AsyncSession) -> None:
    corpus = CorpusRepository(session)
    document = await seed_document(session)
    assert not await corpus.has_source_hash(HASH)

    await corpus.add_version(legal_version(document.id))

    assert await corpus.has_source_hash(HASH)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await corpus.add_version(legal_version(document.id, "20260053"))


async def test_corpus_rows_round_trip(session: AsyncSession) -> None:
    corpus = CorpusRepository(session)
    document = await seed_document(session)
    version = await seed_section_version(session, subsections=("TEST 1.", "TEST 2."))
    fetched = legal_version(document.id)
    source = SectionVersionSource(
        section_version_id=version.id, legal_version_id=fetched.id, eid="chp_5__sec_38v20240836"
    )
    vector = tuple(i / 1024 for i in range(EMBEDDING_DIMENSIONS))
    chunk = Chunk(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        section_version_id=version.id,
        ordinal=0,
        language=Language.FIN,
        text="TEST chunk",
        content_hash=HASH,
        chunk_format="corpus_chunk/v1",
        embedding=vector,
        embed_model="test-embed-model",
    )
    ref = SectionRef(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        from_section_version_id=version.id,
        target_statute_id="434/2003",
        target_section_key="50",
        target_subsection=1,
        kind=RefKind.OTHER_ACT,
        in_corpus=True,
    )

    await corpus.add_version(fetched)
    await corpus.add_source(source)
    await corpus.add_chunk(chunk)
    await corpus.add_ref(ref)

    assert await corpus.get_document("938/2014") == document
    assert await corpus.get_section_version(version.id) == version
    assert await corpus.section_versions(document.id, Language.FIN) == [version]
    assert await corpus.sources_of(version.id) == [source]
    assert await corpus.chunks_of(version.id) == [chunk]
    assert await corpus.refs_from(version.id) == [ref]


async def test_section_version_in_force(session: AsyncSession) -> None:
    corpus = CorpusRepository(session)
    earlier = await seed_section_version(
        session, valid_from=date(2015, 1, 1), valid_to=date(2027, 1, 1)
    )
    later = await seed_section_version(
        session,
        original_version="20260632",
        subsections=("TEST uusi.",),
        valid_from=date(2027, 1, 1),
    )

    # The same key in another statute, in force over the same days, is never the answer.
    await seed_section_version(session, "434/2003", "38", valid_from=date(2015, 1, 1))

    async def in_force(day: date, language: Language = Language.FIN) -> object:
        found = await corpus.section_version_in_force("938/2014", "38", language, day)
        return found.id if found else None

    assert await in_force(date(2014, 12, 31)) is None
    assert await in_force(date(2015, 1, 1)) == earlier.id
    assert await in_force(date(2026, 12, 31)) == earlier.id
    assert await in_force(date(2027, 1, 1)) == later.id
    assert await in_force(date(2027, 1, 1), Language.SWE) is None
    assert (
        await corpus.section_version_in_force("938/2014", "39", Language.FIN, date(2026, 1, 1))
        is None
    )

    # A text correction: the replaced row stays for citations but is no longer in force.
    await corpus.update_section_version(later.evolve(superseded_at=SEEDED_AT))
    assert await in_force(date(2027, 1, 1)) is None


async def test_a_temporary_wording_overlays_the_permanent_one(session: AsyncSession) -> None:
    # ADR-0020 amendment 2026-10-27: the permanent wording keeps its period; on the days both
    # cover, the temporary one is served.
    corpus = CorpusRepository(session)
    permanent = await seed_section_version(session, valid_from=date(2015, 1, 1))
    temporary = await seed_section_version(
        session,
        original_version="20220984",
        subsections=("TEST väliaikainen.",),
        valid_from=date(2022, 12, 9),
        valid_to=date(2023, 1, 1),
        temporary=True,
    )

    # Another section's permanent wording isn't overlaid by § 38's temporary one.
    other = await seed_section_version(session, key="39", valid_from=date(2015, 1, 1))

    async def in_force(day: date, key: str = "38") -> object:
        found = await corpus.section_version_in_force("938/2014", key, Language.FIN, day)
        return found.id if found else None

    assert await in_force(date(2022, 12, 9), "39") == other.id
    assert await in_force(date(2022, 12, 8)) == permanent.id
    assert await in_force(date(2022, 12, 9)) == temporary.id
    assert await in_force(date(2022, 12, 31)) == temporary.id
    assert await in_force(date(2023, 1, 1)) == permanent.id

    # A superseded temporary wording overlays nothing.
    await corpus.update_section_version(temporary.evolve(superseded_at=SEEDED_AT))
    assert await in_force(date(2022, 12, 9)) == permanent.id


async def test_two_permanent_wordings_in_force_on_one_day_are_an_error(
    session: AsyncSession,
) -> None:
    corpus = CorpusRepository(session)
    await seed_section_version(session, valid_from=date(2015, 1, 1))
    await seed_section_version(
        session,
        original_version="20260632",
        subsections=("TEST uusi.",),
        valid_from=date(2020, 1, 1),
    )
    with pytest.raises(MultipleResultsFound):
        await corpus.section_version_in_force("938/2014", "38", Language.FIN, date(2021, 1, 1))


async def test_a_vector_comes_back_as_the_stored_float32_values(session: AsyncSession) -> None:
    # pgvector keeps float32; a double like 1/3 comes back as the nearest float32.
    corpus = CorpusRepository(session)
    version = await seed_section_version(session)
    vector = tuple(1 / (i + 3) for i in range(EMBEDDING_DIMENSIONS))
    chunk = Chunk(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        section_version_id=version.id,
        ordinal=0,
        language=Language.FIN,
        text="TEST chunk",
        content_hash=HASH,
        chunk_format="corpus_chunk/v1",
        embedding=vector,
        embed_model="test-embed-model",
    )

    await corpus.add_chunk(chunk)

    (stored,) = await corpus.chunks_of(version.id)
    assert stored.embedding == tuple(array("f", vector))
    assert stored.embedding != vector


async def test_an_update_changes_validity_and_flags_but_never_the_text(
    session: AsyncSession,
) -> None:
    corpus = CorpusRepository(session)
    version = await seed_section_version(session)
    later = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)

    await corpus.update_section_version(
        version.evolve(
            valid_to=date(2027, 1, 1),
            validity_uncertain=True,
            heading="TEST changed",
            subsections=("TEST changed.",),
            updated_at=later,
        )
    )

    stored = await corpus.get_section_version(version.id)
    assert stored == version.evolve(
        valid_to=date(2027, 1, 1), validity_uncertain=True, updated_at=later
    )


async def test_updating_a_missing_section_version_raises(session: AsyncSession) -> None:
    version = await seed_section_version(session)
    with pytest.raises(NotFoundError):
        await CorpusRepository(session).update_section_version(version.evolve(id=new_id()))


async def test_only_reviewed_parameters_are_served(session: AsyncSession) -> None:
    corpus = CorpusRepository(session)
    source = await seed_section_version(session)
    unreviewed = Parameter(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        name="test.unreviewed",
        value=Decimal(70),
        unit=ParameterUnit.PERCENT,
        valid_from=date(2025, 1, 1),
        valid_to=date(2027, 1, 1),
        source=CorpusParameterSource(section_version_id=source.id),
        source_quote="TEST 70 prosenttia",
        reviewed_by=None,
        reviewed_on=None,
        notes=None,
    )
    reviewed = unreviewed.evolve(
        id=new_id(), name="test.reviewed", reviewed_by="owner", reviewed_on=date(2026, 10, 30)
    )
    await corpus.add_parameter(unreviewed)
    await corpus.add_parameter(reviewed)

    assert await corpus.reviewed_parameter("test.unreviewed", date(2026, 1, 1)) is None
    assert await corpus.reviewed_parameter("test.reviewed", date(2026, 1, 1)) == reviewed.served()
    assert await corpus.reviewed_parameter("test.reviewed", date(2027, 1, 1)) is None
    assert await corpus.reviewed_parameter("test.reviewed", date(2024, 12, 31)) is None


async def test_a_parameter_needs_its_source_section_version(session: AsyncSession) -> None:
    await seed_document(session)
    parameter = Parameter(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        name="test.orphan",
        value=Decimal(1),
        unit=ParameterUnit.EUR,
        valid_from=date(2025, 1, 1),
        valid_to=None,
        source=CorpusParameterSource(section_version_id=new_id()),
        source_quote="TEST 1 euro",
        reviewed_by=None,
        reviewed_on=None,
        notes=None,
    )
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await CorpusRepository(session).add_parameter(parameter)


async def test_corpus_events_round_trip(session: AsyncSession) -> None:
    corpus = CorpusRepository(session)
    event = corpus_event()

    await corpus.add_event(event)

    assert await corpus.get_event(event.id) == event
