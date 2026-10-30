"""Phase 5 end to end: the legal corpus synced from the recorded fixtures and read through the
retrieval tools, on the recorded model answers.

Every act in both languages is synced into an empty database through the corpus commands, each
version's XML stored once, and every chunk gets its vector from corpus-sync's embedding cassette.
Then the questions phase 7 will ask: what 938/2014 § 38 says on either side of 1.1.2027, by the
tool and over HTTP; which sections answer "how long do I have to appeal a housing allowance
decision" (the retrieval eval's queries, replayed from its cassette); what § 35 cites and what
cites it; and which wordings a golden decision's `legal_basis` names on its decision date. A
second sync writes nothing.

The corpus is public data shared by every user, so it is written inside one transaction that is
rolled back (as the retrieval eval does), not committed like the case-file tests' rows.
5.11's parameters (phase 6) and 5.12's deadline sources (deferred) are left out.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

import httpx
import pytest
from integration_support import KEY, TEST_MASTER_KEY
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, signed_token
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.embed_chunks import embed_chunks
from raindeer.config import Settings
from raindeer.corpus.__main__ import EMBED_CASSETTE
from raindeer.corpus.ingest import FixtureSource, StatuteSync, sync_statute
from raindeer.corpus.ingest_chunks import chunk_format
from raindeer.corpus.references import parse_references
from raindeer.corpus.snapshots import InMemoryCorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.corpus.tools import Expansion, expand, get_section, search_corpus
from raindeer.db.models import Base
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.dev.support import SettableClock
from raindeer.domain.corpus import Language, LocatedSection, SectionVersion
from raindeer.domain.ids import new_id
from raindeer.evals.corpus_fixtures import read_manifest
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.retrieval.cli import QUERY_CASSETTE
from raindeer.evals.retrieval.questions import load_questions
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.storage.memory import InMemoryDocumentStore

NOW: Final = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)
ACTOR: Final = Actor.system("corpus-sync")
FIN, SWE = Language.FIN, Language.SWE
CORPUS_TABLES: Final = (
    "legal_documents",
    "legal_versions",
    "legal_sections",
    "section_versions",
    "section_version_sources",
    "section_refs",
    "chunks",
)
# The retrieval eval's appeal questions, asked on their own date (evals/golden/retrieval).
APPEAL_QUESTIONS: Final = ("fi-01", "fi-09")
ASKED_ON: Final = date(2026, 10, 27)


class CountingSnapshots(InMemoryCorpusSnapshotStore):
    """Counts the writes, since a write of an existing key wouldn't change `objects`."""

    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    async def _write(self, key: str, data: bytes) -> None:
        self.writes += 1
        await super()._write(key, data)


class FixedClock:
    def now(self) -> datetime:
        return NOW


def replaying(cassette: Path) -> LlmClient:
    """A client answering from a committed cassette, redacting as the cassette was recorded."""
    return LlmClient(
        base_url="http://gateway.replay.invalid",
        api_key=SecretStr("replay-only-not-a-key"),
        transport=ReplayTransport("replay", cassette),
        tracer=ModelTracer.disabled(),
        external_aliases=RECORDED_EXTERNAL_ALIASES,
    )


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    # Nothing commits, so check the deferred foreign keys before the rollback.
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
async def client(
    migrated_database: str,
    stub: JwksStub,
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    """The API app, reading through the test's transaction, with a signed-in user's token."""
    settings = Settings(
        database_url=migrated_database,
        master_key=TEST_MASTER_KEY,
        oidc_issuer=ISSUER,
        oidc_jwks_url=stub.url,
    )
    app = create_app(settings)
    services = CommandServices(
        session_factory=session_factory,
        key_provider=app.state.key_provider,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=SettableClock(),
        registry=registry,
    )
    app.dependency_overrides[get_command_services] = lambda: services
    headers = {"Authorization": f"Bearer {signed_token(KEY, sub=f'TEST-{new_id()}')}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers=headers
    ) as client:
        yield client


async def sync_all(
    factory: async_sessionmaker[AsyncSession], snapshots: CountingSnapshots
) -> list[StatuteSync]:
    return [
        await sync_statute(
            statute_id,
            languages=tuple(Language),
            source=FixtureSource(),
            snapshots=snapshots,
            session_factory=factory,
            actor=ACTOR,
            clock=FixedClock(),
        )
        for statute_id in STATUTES
    ]


async def corpus_rows(factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    async with factory() as session:
        counts = {}
        for table in CORPUS_TABLES:
            statement = text(f"SELECT count(*) FROM {Base.metadata.tables[table].name}")
            counts[table] = int((await session.execute(statement)).scalar_one())
        return counts


def labels(found: tuple[LocatedSection, ...]) -> set[str]:
    return {f"{located.statute_id} § {located.section_key}" for located in found}


async def wording_on(
    factory: async_sessionmaker[AsyncSession],
    statute_id: str,
    section: str,
    as_of: date,
    language: Language,
) -> SectionVersion:
    async with factory() as session:
        found = await get_section(CorpusRepository(session), statute_id, section, as_of, language)
    assert isinstance(found, SectionVersion), (statute_id, section, as_of, language, found)
    return found


async def test_the_corpus_syncs_from_the_fixtures_and_answers_the_retrieval_tools(
    session_factory: async_sessionmaker[AsyncSession], client: httpx.AsyncClient
) -> None:
    factory = session_factory
    assert set((await corpus_rows(factory)).values()) == {0}

    # Sync: every act in both languages, each listed version's XML stored once.
    snapshots = CountingSnapshots()
    first = await sync_all(factory, snapshots)
    manifest = read_manifest()["statutes"]
    recorded = sum(len(manifest[s][lang]["versions"]) for s in STATUTES for lang in manifest[s])
    assert {(s.statute_id, r.language) for s in first for r in s.languages} == {
        (s, lang) for s in STATUTES for lang in Language
    }
    assert len(snapshots.objects) == snapshots.writes == recorded
    rows = await corpus_rows(factory)
    assert rows["legal_documents"] == len(STATUTES)
    assert rows["legal_versions"] == recorded
    assert all(count > 0 for count in rows.values()), rows

    # Embeddings: the committed cassette answers every chunk of a fresh sync.
    async with replaying(EMBED_CASSETTE) as corpus_llm:
        embedded = await embed_chunks(
            factory, corpus_llm, actor=ACTOR, text_format=chunk_format(), clock=FixedClock()
        )
    assert embedded.unavailable is None
    assert embedded.counts["chunks_pending"] == rows["chunks"]
    assert embedded.counts["chunks_left"] == 0

    # get_section: 938/2014 § 38 changes on 1.1.2027 (632/2026); both wordings are served.
    enacted = await wording_on(factory, "938/2014", "38", date(2026, 12, 31), FIN)
    amended = await wording_on(factory, "938/2014", "38", date(2027, 1, 1), FIN)
    assert (enacted.original_version, enacted.valid_from, enacted.valid_to) == (
        "original",
        date(2015, 1, 1),
        date(2027, 1, 1),
    )
    assert (amended.original_version, amended.valid_from, amended.valid_to) == (
        "20260632",
        date(2027, 1, 1),
        None,
    )
    assert enacted.subsections != amended.subsections
    # The section endpoint serves the same wordings, with their Finlex links.
    for wording in (enacted, amended):
        response = await client.get(f"/v1/corpus/section-versions/{wording.id}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert (body["statute_id"], body["section_key"], body["label"]) == (
            "938/2014",
            "38",
            "38 §",
        )
        assert body["subsections"] == list(wording.subsections)
        assert body["valid_from"] == wording.valid_from.isoformat()
        assert body["finlex"]["url"].startswith("https://opendata.finlex.fi/")

    # search_corpus: the appeal questions find the housing allowance appeal section, reranked.
    questions = {q.id: q for q in load_questions().questions}
    section_35 = await wording_on(factory, "938/2014", "35", ASKED_ON, FIN)
    async with replaying(QUERY_CASSETTE) as query_llm:
        for question_id in APPEAL_QUESTIONS:
            question = questions[question_id]
            assert (question.language, question.as_of) == (FIN, ASKED_ON)
            async with factory() as session:
                result = await search_corpus(
                    CorpusRepository(session),
                    question.question,
                    question.as_of,
                    question.language,
                    embedder=query_llm,
                    reranker=query_llm,
                )
            assert result.reranked, question_id
            assert len(result.hits) == 5
            top = result.hits[0]
            assert (top.statute_id, top.section_key, top.section_version.id) == (
                "938/2014",
                "35",
                section_35.id,
            ), question_id

    # expand: what § 35 cites and what cites it, at the wordings served on the date.
    async with factory() as session:
        expansion = await expand(CorpusRepository(session), section_35.id, ASKED_ON)
    assert isinstance(expansion, Expansion)
    # § 35 cites no other section of the corpus; § 37 (a late appeal) names "35 §:ssä säädetyn
    # määräajan".
    assert expansion.references == ()
    assert labels(expansion.referenced_by) == {"938/2014 § 37"}
    (citing,) = expansion.referenced_by
    assert citing.section_version == await wording_on(factory, "938/2014", "37", ASKED_ON, FIN)

    # A golden decision's legal_basis names a wording in force on its decision date.
    golden = load_golden(GOLDEN_DIR)
    for document_id, language in (("sanna-housing-allowance", FIN), ("mikael-bostadsbidrag", SWE)):
        extraction = golden[document_id].extraction
        assert extraction is not None
        decided = date.fromisoformat(extraction["decision_date"])
        (basis,) = extraction["legal_basis"]
        parsed = parse_references([basis], language=language, statute_id=None)
        assert parsed.unresolved == ()
        (target,) = parsed.targets
        assert (target.statute_id, target.section_key) == ("938/2014", "7")
        wording = await wording_on(factory, target.statute_id, "7", decided, language)
        assert wording.language is language
        assert wording.valid_from <= decided
        assert wording.valid_to is None or decided < wording.valid_to

    # A second sync of the same fixtures writes no corpus row but its events, stores no XML and
    # embeds nothing.
    second = await sync_all(factory, snapshots)
    for synced in second:
        for result in synced.languages:
            assert result.outcome is not None
            assert set(result.outcome.counts.values()) == {0}, (synced.statute_id, result.language)
    assert await corpus_rows(factory) == rows
    assert snapshots.writes == recorded
    async with replaying(EMBED_CASSETTE) as corpus_llm:
        again = await embed_chunks(
            factory, corpus_llm, actor=ACTOR, text_format=chunk_format(), clock=FixedClock()
        )
    assert again.counts["chunks_pending"] == 0
