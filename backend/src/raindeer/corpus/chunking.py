"""Chunks of a section version (ADR-0021, task 5.9): the text that is indexed and embedded. Pure.

One chunk per section version, in the `corpus_chunk` format: the act, the chapter and the section
above the section's subsections. A section whose text is over the budget is split at subsection
boundaries, each part under the same header; a single subsection over the budget stays whole.
Every chunk cites its section version. The format is passed in (the prompt registry reads it),
so this module stays free of I/O.
"""

import hashlib
from collections.abc import Iterable
from typing import Protocol

from raindeer.corpus.history import HistoricalWording
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import NonEmptyText, Sha256Hex

# About 1,500 tokens at an assumed 3 characters per token for Finnish and Swedish (ADR-0021: set
# from the embedding and rerank models' context); counted on the whole rendered chunk.
CHUNK_BUDGET_CHARS = 4500
# Chunks per embedding request.
EMBED_BATCH_SIZE = 32


class ChunkFormat(Protocol):
    """The `corpus_chunk` text format (`prompts.registry.TextFormat`)."""

    def render(self, /, **values: str) -> str: ...


class ChunkSource(DomainModel):
    """What a section version's chunks are made of; `chapter` is "" outside chapters."""

    statute: NonEmptyText
    chapter: str
    section: NonEmptyText
    subsections: tuple[str, ...]


class ChunkText(DomainModel):
    ordinal: int
    text: NonEmptyText
    content_hash: Sha256Hex


def _joined(*parts: str | None) -> str:
    return " ".join(part for part in parts if part)


def source_of(statute_id: str, title: str, wording: HistoricalWording) -> ChunkSource:
    """A wording's chunk source; `title` is the act's title in the wording's language."""
    return ChunkSource(
        statute=f"{title} ({statute_id})",
        chapter=_joined(wording.chapter_label, wording.chapter_heading),
        section=_joined(wording.label, wording.heading),
        subsections=wording.subsections,
    )


def _render(source: ChunkSource, text_format: ChunkFormat, subsections: list[str]) -> str:
    return text_format.render(
        statute=source.statute,
        chapter=source.chapter,
        section=source.section,
        text="\n\n".join(subsections),
    )


def chunk_section(
    source: ChunkSource, text_format: ChunkFormat, *, budget: int = CHUNK_BUDGET_CHARS
) -> tuple[ChunkText, ...]:
    """The chunks of one section version in order: subsections packed greedily into chunks of at
    most `budget` characters."""
    groups: list[list[str]] = []
    current: list[str] = []
    for subsection in source.subsections:
        if current and len(_render(source, text_format, [*current, subsection])) > budget:
            groups.append(current)
            current = []
        current.append(subsection)
    groups.append(current)
    chunks = []
    for ordinal, group in enumerate(groups):
        text = _render(source, text_format, group)
        chunks.append(
            ChunkText(
                ordinal=ordinal, text=text, content_hash=hashlib.sha256(text.encode()).hexdigest()
            )
        )
    return tuple(chunks)


def embed_batches(
    content_hashes: Iterable[str], *, size: int = EMBED_BATCH_SIZE
) -> tuple[tuple[str, ...], ...]:
    """Distinct content hashes in sorted order, in batches of `size`: the same chunks always make
    the same requests, so a recorded cassette replays (ADR-0021)."""
    ordered = sorted(set(content_hashes))
    return tuple(tuple(ordered[i : i + size]) for i in range(0, len(ordered), size))
