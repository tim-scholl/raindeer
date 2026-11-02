"""Chunks and their vectors (task 5.9, ADR-0021): the chunks stage writes chunk rows with the
statute's transaction; `embed_chunks` embeds them afterwards with the fake embedder. A fixture
edited for a test carries the word TEST in its changed text."""

from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

import pytest
from fakes import FakeEmbedder, fake_vector
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import EditedSource, count_rows, sync

from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.embed_chunks import EmbedOutcome, embed_chunks
from raindeer.commands.corpus.ingest_statute import CorpusActorError
from raindeer.corpus.chunking import embed_batches
from raindeer.corpus.ingest_chunks import chunk_format, record_embeddings
from raindeer.corpus.statutes import STATUTES
from raindeer.db.models import Base
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Chunk
from raindeer.domain.ids import new_id
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import BUDGET_EXCEEDED, ModelRequestError
from raindeer.llm.types import CallContext, EmbedResult
from raindeer.security.public import PublicText

NOW = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)
ACTOR = Actor.system("corpus-sync")
CHUNKS = Base.metadata.tables["chunks"]


class FixedClock:
    def now(self) -> datetime:
        return NOW


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def embed(
    factory: async_sessionmaker[AsyncSession],
    embedder: FakeEmbedder,
    *,
    reembed: bool = False,
    batch_size: int = 32,
    actor: Actor = ACTOR,
) -> EmbedOutcome:
    return await embed_chunks(
        factory,
        embedder,
        actor=actor,
        text_format=chunk_format(),
        reembed=reembed,
        batch_size=batch_size,
        clock=FixedClock(),
    )


async def stored_chunks(factory: async_sessionmaker[AsyncSession]) -> list[Chunk]:
    async with factory() as session:
        ids = (await session.execute(select(CHUNKS.c.section_version_id).distinct())).scalars()
        corpus = CorpusRepository(session)
        return [chunk for id in sorted(ids) for chunk in await corpus.chunks_of(id)]


async def test_every_fixture_section_version_gets_chunks_with_a_tsv_and_a_vector(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    synced = [await sync(session_factory, statute_id) for statute_id in STATUTES]
    chunks_new = sum(
        r.outcome.counts["chunks_new"] for s in synced for r in s.languages if r.outcome
    )
    # Task 5.9's pinned fixture counts (`test_corpus_chunking.py`): one wording splits in two.
    assert await count_rows(session_factory, "chunks") == chunks_new == 1188
    async with session_factory() as session:
        versions = Base.metadata.tables["section_versions"]
        without = select(func.count()).where(
            ~select(CHUNKS.c.id).where(CHUNKS.c.section_version_id == versions.c.id).exists()
        )
        assert (await session.execute(without)).scalar_one() == 0
        empty_tsv = select(func.count()).where(
            CHUNKS.c.tsv.is_(None) | (func.length(CHUNKS.c.tsv) == 0)
        )
        assert (await session.execute(empty_tsv)).scalar_one() == 0

    embedder = FakeEmbedder()
    outcome = await embed(session_factory, embedder)

    chunks = await stored_chunks(session_factory)
    assert all(chunk.chunk_format == "corpus_chunk/v1" for chunk in chunks)
    assert all(chunk.embedding == fake_vector(chunk.text) for chunk in chunks)
    assert {chunk.embed_model for chunk in chunks} == {"raindeer-embed"}
    distinct = len({chunk.content_hash for chunk in chunks})
    assert distinct == 1181
    assert dict(outcome.counts) == {
        "chunks_pending": 1188,
        "chunks_copied": 0,
        "chunks_embedded": 1188,
        "embed_requests": len(embed_batches(c.content_hash for c in chunks)),
        "chunks_left": 0,
    }
    assert outcome.unavailable is None
    # Each distinct text once, in the batches `embed_batches` makes, under the format's context.
    texts = {chunk.content_hash: chunk.text for chunk in chunks}
    batches = embed_batches(texts)
    assert embedder.calls == [tuple(texts[h] for h in batch) for batch in batches]
    assert set(embedder.contexts) == {
        CallContext("corpus_chunk", "v1", embedder.contexts[0].correlation_id)
    }

    second = FakeEmbedder()
    again = await embed(session_factory, second)
    assert second.calls == []
    assert set(again.counts.values()) == {0}


async def test_a_changed_section_embeds_only_its_chunk(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    await embed(session_factory, FakeEmbedder())
    edited = EditedSource(
        edits={"fin@20260211": (b"asioinnin sujuvuutta", b"asioinnin TEST-sujuvuutta")}
    )
    synced = await sync(session_factory, "13/2003", edited)
    assert synced.languages[0].outcome is not None
    assert synced.languages[0].outcome.counts["chunks_new"] == 1

    embedder = FakeEmbedder()
    outcome = await embed(session_factory, embedder)

    assert len(embedder.calls) == 1
    (inputs,) = embedder.calls
    assert len(inputs) == 1 and "TEST-sujuvuutta" in inputs[0]
    assert outcome.counts["chunks_embedded"] == 1


async def test_chunk_texts_go_out_as_public_text(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # Statute text is public: a hosted embed alias takes it unredacted (ADR-0022).
    await sync(session_factory, "13/2003")
    embedder = FakeEmbedder()
    await embed(session_factory, embedder)

    assert embedder.calls
    assert all(isinstance(text, PublicText) for batch in embedder.calls for text in batch)


async def test_an_outage_leaves_chunks_without_vectors_and_the_next_run_fills_them(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    pending = await count_rows(session_factory, "chunks")

    down = FakeEmbedder()
    down.down = True
    outcome = await embed(session_factory, down)

    assert outcome.unavailable is not None and "TEST gateway down" in outcome.unavailable
    assert outcome.counts["chunks_left"] == pending
    assert outcome.counts["chunks_embedded"] == 0
    assert all(chunk.embedding is None for chunk in await stored_chunks(session_factory))
    async with session_factory() as session:
        event = await CorpusRepository(session).get_event(outcome.event_id)
    assert event is not None and event.command == "embed_chunks"
    assert event.result == outcome.counts

    filled = await embed(session_factory, FakeEmbedder())
    assert filled.counts["chunks_embedded"] == pending
    assert all(chunk.embedding is not None for chunk in await stored_chunks(session_factory))


class RejectingEmbedder(FakeEmbedder):
    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason

    async def embed(self, alias: Alias, inputs: Sequence[str], ctx: CallContext) -> EmbedResult:
        raise ModelRequestError(alias, status_code=429, reason=self.reason, attempts=1)


async def test_a_spent_budget_stops_the_run_like_an_outage(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    pending = await count_rows(session_factory, "chunks")

    outcome = await embed(session_factory, RejectingEmbedder(BUDGET_EXCEEDED))

    assert outcome.unavailable == BUDGET_EXCEEDED
    assert outcome.counts["chunks_left"] == pending
    async with session_factory() as session:
        event = await CorpusRepository(session).get_event(outcome.event_id)
    assert event is not None and event.result == outcome.counts


async def test_another_rejected_request_is_raised(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    with pytest.raises(ModelRequestError):
        await embed(session_factory, RejectingEmbedder("status 401"))


async def test_an_outage_mid_run_keeps_the_batches_already_embedded(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    pending = await count_rows(session_factory, "chunks")

    outcome = await embed(session_factory, FakeEmbedder(fail_after=1), batch_size=5)

    assert outcome.counts["embed_requests"] == 1
    assert outcome.counts["chunks_embedded"] == 5
    assert outcome.counts["chunks_left"] == pending - 5
    chunks = await stored_chunks(session_factory)
    assert sum(chunk.embedding is not None for chunk in chunks) == 5


async def test_a_text_already_embedded_is_copied_without_a_call(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync(session_factory, "13/2003")
    await embed(session_factory, FakeEmbedder())
    first, second = (await stored_chunks(session_factory))[:2]
    # A chunk of another section version with the same text, as a re-enacted wording would have.
    async with session_factory() as session, session.begin():
        copy = first.evolve(
            id=new_id(),
            section_version_id=second.section_version_id,
            ordinal=5,
            embedding=None,
            embed_model=None,
        )
        await CorpusRepository(session).add_chunk(copy)

    embedder = FakeEmbedder()
    outcome = await embed(session_factory, embedder)

    assert embedder.calls == []
    assert (outcome.counts["chunks_copied"], outcome.counts["chunks_embedded"]) == (1, 0)
    async with session_factory() as session:
        stored = await CorpusRepository(session).chunks_of(second.section_version_id)
    assert stored[-1].id == copy.id and stored[-1].embedding == first.embedding


async def test_reembed_replaces_every_vector_of_the_format(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # The gateway reports the alias, not the model behind it, so a model swap is re-embedded on
    # purpose (ADR-0021 amendment, task 5.9).
    await sync(session_factory, "13/2003")
    await embed(session_factory, FakeEmbedder())
    total = await count_rows(session_factory, "chunks")

    unchanged = FakeEmbedder(model="raindeer-embed-swapped")
    assert (await embed(session_factory, unchanged)).counts["chunks_pending"] == 0
    swapped = FakeEmbedder(model="raindeer-embed-swapped")
    outcome = await embed(session_factory, swapped, reembed=True)

    assert outcome.counts["chunks_embedded"] == total
    chunks = await stored_chunks(session_factory)
    assert {chunk.embed_model for chunk in chunks} == {"raindeer-embed-swapped"}


async def test_a_reembed_cut_short_says_so_and_a_normal_run_does_not_resume_it(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # Every chunk still has a vector, so only another `reembed` finishes the swap.
    await sync(session_factory, "13/2003")
    await embed(session_factory, FakeEmbedder())

    swapped = FakeEmbedder(model="raindeer-embed-swapped", fail_after=1)
    outcome = await embed(session_factory, swapped, reembed=True, batch_size=5)

    assert outcome.reembed and outcome.unavailable is not None
    assert outcome.counts["chunks_left"] > 0
    assert (await embed(session_factory, FakeEmbedder())).counts["chunks_pending"] == 0


async def test_only_a_system_job_embeds(session_factory: async_sessionmaker[AsyncSession]) -> None:
    await sync(session_factory, "13/2003")
    events = await count_rows(session_factory, "corpus_events")
    embedder = FakeEmbedder()

    for actor in (Actor.agent("explainer"), Actor.user(new_id())):
        with pytest.raises(CorpusActorError):
            await embed(session_factory, embedder, actor=actor)

    assert embedder.calls == []
    assert await count_rows(session_factory, "corpus_events") == events


def test_the_chunk_format_is_embedded_on_the_embed_alias() -> None:
    assert chunk_format().alias is Alias.EMBED
    assert (chunk_format().name, chunk_format().version) == ("corpus_chunk", "v1")


async def test_the_fixture_recording_sends_public_text() -> None:
    embedder = FakeEmbedder()
    await record_embeddings(embedder, {"b" * 64: "TEST b", "a" * 64: "TEST a"}, batch_size=1)

    assert embedder.calls == [("TEST a",), ("TEST b",)]
    assert all(isinstance(text, PublicText) for batch in embedder.calls for text in batch)
