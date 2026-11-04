"""The corpus embedding cassette (task 5.9, ADR-0021): `record_embeddings` records from the
fixtures without a database; a fresh sync and `embed_chunks` must send exactly those requests, so
replaying the cassette reproduces every vector, and a changed chunk is a miss naming its request.
"""

import json
from array import array
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from fakes import fake_vector
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import EditedSource, sync

from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.embed_chunks import EmbedOutcome, embed_chunks
from raindeer.corpus import __main__ as corpus_main
from raindeer.corpus.__main__ import EMBED_CASSETTE
from raindeer.corpus.chunking import embed_batches
from raindeer.corpus.ingest import FixtureSource, chunk_texts
from raindeer.corpus.ingest_chunks import chunk_format, record_embeddings
from raindeer.corpus.statutes import STATUTES
from raindeer.db.models import Base
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Chunk
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelRequestError
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.security.public import public_text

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


def client(transport: httpx2.AsyncBaseTransport) -> LlmClient:
    return LlmClient(
        base_url="http://gateway.test", api_key=SecretStr("TEST-key"), transport=transport
    )


def fake_gateway(request: httpx2.Request) -> httpx2.Response:
    """Answers an embedding request like LiteLLM, with the fake vectors."""
    inputs = json.loads(request.content)["input"]
    data = [
        {"object": "embedding", "index": i, "embedding": list(fake_vector(t))}
        for i, t in enumerate(inputs)
    ]
    body = {
        "object": "list",
        "data": data,
        "model": "raindeer-embed",
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }
    return httpx2.Response(200, json=body)


# Two small acts, so recording through the fake gateway stays quick; the committed cassette's test
# covers every act.
SMALL_ACTS = ("150/1930", "13/2003")


async def fixture_texts(statute_ids: Sequence[str] = tuple(STATUTES)) -> dict[str, str]:
    # What `just corpus-sync --fixtures --record` embeds (`corpus.__main__._record`).
    return await chunk_texts(statute_ids, FixtureSource())


async def sync_and_replay(
    factory: async_sessionmaker[AsyncSession],
    cassette: Path,
    statute_ids: Sequence[str] = tuple(STATUTES),
) -> EmbedOutcome:
    for statute_id in statute_ids:
        await sync(factory, statute_id)
    return await replay(factory, cassette)


async def replay(factory: async_sessionmaker[AsyncSession], cassette: Path) -> EmbedOutcome:
    async with client(ReplayTransport("replay", cassette)) as llm:
        return await embed_chunks(
            factory, llm, actor=ACTOR, text_format=chunk_format(), clock=FixedClock()
        )


async def stored_chunks(factory: async_sessionmaker[AsyncSession]) -> list[Chunk]:
    async with factory() as session:
        ids = (await session.execute(select(CHUNKS.c.section_version_id).distinct())).scalars()
        corpus = CorpusRepository(session)
        return [chunk for id in sorted(ids) for chunk in await corpus.chunks_of(id)]


def float32(vector: list[float]) -> tuple[float, ...]:
    return tuple(array("f", vector))


async def test_a_recording_from_the_fixtures_replays_a_fresh_sync(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    cassette = tmp_path / "embeddings.json.gz"
    texts = await fixture_texts(SMALL_ACTS)
    recording = ReplayTransport("record", cassette, inner=httpx2.MockTransport(fake_gateway))
    async with client(recording) as llm:
        requests = await record_embeddings(llm, texts, batch_size=8)
    assert requests == len(embed_batches(texts, size=8)) > 1

    for statute_id in SMALL_ACTS:
        await sync(session_factory, statute_id)
    async with client(ReplayTransport("replay", cassette)) as llm:
        outcome = await embed_chunks(
            session_factory,
            llm,
            actor=ACTOR,
            text_format=chunk_format(),
            batch_size=8,
            clock=FixedClock(),
        )

    chunks = await stored_chunks(session_factory)
    assert outcome.counts["chunks_embedded"] == len(chunks) >= len(texts)
    assert outcome.counts["embed_requests"] == requests
    assert all(chunk.embedding == fake_vector(chunk.text) for chunk in chunks)


async def test_the_committed_cassette_reproduces_every_vector_and_misses_a_changed_chunk(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    texts = await fixture_texts()
    assert (len(texts), len(embed_batches(texts))) == (1181, 37)
    expected: dict[str, tuple[float, ...]] = {}
    async with client(ReplayTransport("replay", EMBED_CASSETTE)) as llm:
        text_format = chunk_format()
        for batch in embed_batches(texts):
            result = await llm.embed(
                text_format.alias, [public_text(texts[h]) for h in batch], text_format.context()
            )
            assert result.model is not None
            expected |= {h: float32(v) for h, v in zip(batch, result.vectors, strict=True)}

    outcome = await sync_and_replay(session_factory, EMBED_CASSETTE)

    assert (outcome.counts["chunks_embedded"], outcome.counts["embed_requests"]) == (1188, 37)
    chunks = await stored_chunks(session_factory)
    assert len(chunks) == 1188
    assert all(chunk.embedding == expected[chunk.content_hash] for chunk in chunks)
    assert all(len(chunk.embedding or ()) == 1024 for chunk in chunks)

    edited = EditedSource(
        edits={"fin@20260211": (b"asioinnin sujuvuutta", b"asioinnin TEST-sujuvuutta")}
    )
    await sync(session_factory, "13/2003", edited)
    with pytest.raises(CassetteMissError, match="no recorded answer") as caught:
        await replay(session_factory, EMBED_CASSETTE)
    assert caught.value.cassette == EMBED_CASSETTE
    assert caught.value.request_hash in str(caught.value)


def test_a_recording_stopped_by_a_spent_budget_names_the_partial_cassette(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def capped() -> tuple[int, int]:
        raise ModelRequestError(Alias.EMBED, status_code=429, reason="budget_exceeded", attempts=1)

    monkeypatch.setattr(corpus_main, "_record", capped)

    assert corpus_main._record_main() == 3
    err = capsys.readouterr().err
    assert "budget_exceeded" in err
    assert f"git checkout -- {EMBED_CASSETTE}" in err
