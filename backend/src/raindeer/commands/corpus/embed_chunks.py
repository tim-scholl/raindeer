"""`embed_chunks`: vectors for the corpus chunks, after their statute's transaction (ADR-0021).

`ingest_statute` writes chunks without vectors; this command embeds them afterwards, so no
transaction is open during a model call and a model outage leaves the text searchable:
- the chunks of the given format without a vector (all of them with `reembed`) are embedded on
  the embed alias, each distinct text once, in batches of content hashes in sorted order
  (`chunking.embed_batches`), so a recorded cassette replays; each batch is one call and one
  short transaction;
- a chunk whose text another chunk of the format already has a vector for gets that vector,
  without a call (not with `reembed`);
- chunk texts go out as public text: statute text is no one's data (ADR-0022);
- `embed_model` is the model the gateway reports. LiteLLM reports the alias, so a new model
  behind the embed alias is re-embedded on purpose with `reembed` (ADR-0021 amendment, 5.9);
- `ModelUnavailableError` stops the run: batches stored before stay, the rest wait for the next
  run, and the outcome says why. So does a spent gateway budget (`ModelRequestError`, `reason`
  `budget_exceeded`, task 7.4b). A `reembed` cut short leaves every chunk with a vector, old or
  new, so only another `reembed` finishes it. Any other error is raised (a bug or a cassette
  miss);
- one `corpus_events` row with the counts, also when nothing was pending or the model was down.
"""

import hashlib
import json
from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock, SystemClock
from raindeer.commands.corpus.ingest_statute import CorpusActorError
from raindeer.corpus.chunking import EMBED_BATCH_SIZE, embed_batches
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import Chunk, CorpusEvent, Sha256Hex
from raindeer.domain.ids import new_id
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import BUDGET_EXCEEDED, ModelRequestError, ModelUnavailableError
from raindeer.llm.types import CallContext, EmbedResult
from raindeer.prompts.registry import TextFormat
from raindeer.security.public import public_text

COMMAND = "embed_chunks"


class Embedder(Protocol):
    """`LlmClient.embed`, or a fake in tests."""

    async def embed(self, alias: Alias, inputs: Sequence[str], ctx: CallContext) -> EmbedResult: ...


class EmbedOutcome(DomainModel):
    event_id: UUID
    counts: dict[str, int]
    # Why the run stopped early; the chunks counted as left have no vector yet (with `reembed`:
    # still the earlier one).
    unavailable: str | None = None
    reembed: bool = False


def _input_hash(chunk_format: str, pending: Sequence[Chunk], reembed: bool) -> Sha256Hex:
    canonical = json.dumps(
        {
            "chunk_format": chunk_format,
            "reembed": reembed,
            "chunks": sorted([str(chunk.id), chunk.content_hash] for chunk in pending),
        }
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


async def _store(session_factory: async_sessionmaker[AsyncSession], rows: Sequence[Chunk]) -> None:
    if not rows:
        return
    async with session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        for row in rows:
            await corpus.update_chunk_embedding(row)


async def embed_chunks(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    *,
    actor: Actor,
    text_format: TextFormat,
    reembed: bool = False,
    batch_size: int = EMBED_BATCH_SIZE,
    clock: Clock | None = None,
    correlation_id: UUID | None = None,
) -> EmbedOutcome:
    """Embed the chunks of `text_format` that wait for a vector. Only a system job writes the
    corpus (AGENTS.md rule 3)."""
    if actor.kind is not ActorKind.SYSTEM:
        raise CorpusActorError(f"{COMMAND} is for system jobs, not {actor.kind}")
    now = (clock or SystemClock()).now()
    correlation_id = correlation_id or new_id()
    chunk_format = f"{text_format.name}/{text_format.version}"

    async with session_factory() as session:
        corpus = CorpusRepository(session)
        pending = await corpus.chunks_to_embed(chunk_format, every=reembed)
        hashes = {chunk.content_hash for chunk in pending}
        known = {} if reembed else await corpus.embedded_chunks(chunk_format, hashes)

    copied = [
        chunk.evolve(
            embedding=known[chunk.content_hash].embedding,
            embed_model=known[chunk.content_hash].embed_model,
            updated_at=now,
        )
        for chunk in pending
        if chunk.content_hash in known
    ]
    await _store(session_factory, copied)

    by_hash: dict[str, list[Chunk]] = {}
    for chunk in pending:
        if chunk.content_hash not in known:
            by_hash.setdefault(chunk.content_hash, []).append(chunk)
    embedded = requests = 0
    unavailable: str | None = None
    context = text_format.context(str(correlation_id))
    for batch in embed_batches(by_hash, size=batch_size):
        try:
            result = await embedder.embed(
                text_format.alias, [public_text(by_hash[h][0].text) for h in batch], context
            )
        except ModelUnavailableError as error:
            unavailable = error.reason
            break
        except ModelRequestError as error:
            if error.reason != BUDGET_EXCEEDED:
                raise
            unavailable = error.reason
            break
        requests += 1
        # The chunk invariant needs a model next to a vector; the alias if none is reported.
        model = result.model or text_format.alias.value
        rows = [
            chunk.evolve(embedding=tuple(vector), embed_model=model, updated_at=now)
            for content_hash, vector in zip(batch, result.vectors, strict=True)
            for chunk in by_hash[content_hash]
        ]
        await _store(session_factory, rows)
        embedded += len(rows)

    counts = {
        "chunks_pending": len(pending),
        "chunks_copied": len(copied),
        "chunks_embedded": embedded,
        "embed_requests": requests,
        "chunks_left": len(pending) - len(copied) - embedded,
    }
    event = CorpusEvent(
        id=new_id(),
        command=COMMAND,
        actor_kind=actor.kind,
        actor_id=actor.id,
        input_hash=_input_hash(chunk_format, pending, reembed),
        result=counts,
        correlation_id=correlation_id,
        created_at=now,
    )
    async with session_factory() as session, session.begin():
        await CorpusRepository(session).add_event(event)
    return EmbedOutcome(event_id=event.id, counts=counts, unavailable=unavailable, reembed=reembed)
