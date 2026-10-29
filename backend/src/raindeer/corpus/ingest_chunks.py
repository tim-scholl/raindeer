"""Ingest stage: chunks for the new section versions (task 5.9, ADR-0021).

Each new wording becomes one or more `chunks` rows in the `corpus_chunk` format
(`corpus/chunking.py`); the database fills `tsv`. The stage returns rows; `ingest_statute` writes
them in its transaction, without vectors: `embed_chunks` embeds them after the commit, so a model
outage never holds or rolls back a statute. Rows carry their section version's timestamps.
`has_rows` tells the backfill (task 5.15) which stored section versions already have chunks of
the current format.

`record_embeddings` records the corpus embedding cassette from the fixtures without a database:
the same texts in the same batches `embed_chunks` sends for a fresh sync (task 5.9; the replay
test in `tests/corpus/test_corpus_embed_replay.py` holds the two together).
"""

from collections.abc import Collection, Mapping
from functools import cache
from uuid import UUID

from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.commands.corpus.ingest_statute import IngestStatute, NewWording, StageRows
from raindeer.corpus.chunking import (
    EMBED_BATCH_SIZE,
    ChunkSource,
    chunk_section,
    embed_batches,
    source_of,
)
from raindeer.corpus.history import StatuteHistory
from raindeer.corpus.statutes import get_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Chunk, SectionVersion
from raindeer.domain.ids import new_id
from raindeer.prompts.registry import TextFormat, load_format
from raindeer.security.public import public_text

CHUNK_FORMAT = ("corpus_chunk", "v1")


@cache
def chunk_format() -> TextFormat:
    """The current chunk format; a new version re-chunks and re-embeds (ADR-0021)."""
    return load_format(*CHUNK_FORMAT)


def format_id(text_format: TextFormat) -> str:
    """The `chunks.chunk_format` value, e.g. `corpus_chunk/v1`."""
    return f"{text_format.name}/{text_format.version}"


def section_chunks(
    version: SectionVersion, source: ChunkSource, text_format: TextFormat
) -> tuple[Chunk, ...]:
    """A section version's chunk rows, without vectors."""
    return tuple(
        Chunk(
            id=new_id(),
            created_at=version.created_at,
            updated_at=version.created_at,
            section_version_id=version.id,
            ordinal=chunk.ordinal,
            language=version.language,
            text=chunk.text,
            content_hash=chunk.content_hash,
            chunk_format=format_id(text_format),
        )
        for chunk in chunk_section(source, text_format)
    )


async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
    text_format = chunk_format()
    title = get_statute(command.statute_id).titles[command.language]
    chunks = [
        chunk
        for item in new
        for chunk in section_chunks(
            item.section_version, source_of(command.statute_id, title, item.wording), text_format
        )
    ]
    return StageRows(chunks=tuple(chunks))


async def has_rows(corpus: CorpusRepository, ids: Collection[UUID]) -> set[UUID]:
    """The section versions among `ids` with chunks of the current format; an older format's
    don't count, so a new format is written next to them."""
    return await corpus.section_versions_with_chunks(ids, format_id(chunk_format()))


def history_chunk_texts(statute_id: str, history: StatuteHistory) -> dict[str, str]:
    """Every chunk text of a history's wordings, by content hash: what a fresh sync stores."""
    text_format = chunk_format()
    title = get_statute(statute_id).titles[history.language]
    return {
        chunk.content_hash: chunk.text
        for wording in history.wordings
        for chunk in chunk_section(source_of(statute_id, title, wording), text_format)
    }


async def record_embeddings(
    embedder: Embedder, texts: Mapping[str, str], *, batch_size: int = EMBED_BATCH_SIZE
) -> int:
    """Embed `texts` in `embed_chunks`'s batches; returns the number of requests."""
    text_format = chunk_format()
    batches = embed_batches(texts, size=batch_size)
    for batch in batches:
        await embedder.embed(
            text_format.alias,
            [public_text(texts[content_hash]) for content_hash in batch],
            text_format.context(),
        )
    return len(batches)
