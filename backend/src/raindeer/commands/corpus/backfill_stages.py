"""`backfill_stages`: the ingest stages' rows for stored section versions without them (task 5.15).

`ingest_statute` runs the stages (references 5.8, chunks 5.9) for new wordings only, so section
versions stored before a stage existed, or before a new chunk format, have none of its rows. This
command, in one transaction per statute and language (ADR-0020):
- matches the stored section versions to the history the sync built, by key, original version
  and content hash, as `plan_ingest` does; one no current version shows is counted and left, as
  a fresh sync wouldn't store it;
- runs each stage for the matched section versions that have none of its rows (`has_rows`), so
  the rows are those a fresh sync writes; a second backfill writes none;
- writes the rows with the run's time, not their section version's: they are made now;
- writes one `corpus_events` row with the counts, also when nothing was missing.

Chunks wait for `embed_chunks` afterwards, as after a sync.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock, SystemClock
from raindeer.commands.corpus.ingest_statute import (
    CorpusActorError,
    IngestStatute,
    NewWording,
    Stage,
    StageRows,
    input_hash,
)
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import CorpusEvent, SectionVersion, Sha256Hex
from raindeer.domain.ids import new_id

COMMAND = "backfill_stages"

# Which of these section versions already have the stage's rows.
type HasRows = Callable[[CorpusRepository, Collection[UUID]], Awaitable[set[UUID]]]


@dataclass(frozen=True)
class BackfillStage:
    """An ingest stage and how to tell the section versions that have its rows."""

    name: str
    stage: Stage
    has_rows: HasRows


class BackfillOutcome(DomainModel):
    event_id: UUID
    counts: Mapping[str, int]


def match_history(
    stored: Sequence[SectionVersion], keys: Mapping[UUID, str], command: IngestStatute
) -> tuple[tuple[NewWording, ...], int]:
    """The stored section versions with their history wordings, and how many have none."""
    wordings = {
        (w.id.key, w.id.original_version, w.id.content_hash): w for w in command.history.wordings
    }
    matched: list[NewWording] = []
    for version in stored:
        wording = wordings.get(
            (keys[version.section_id], version.original_version, version.content_hash)
        )
        if wording is not None:
            matched.append(NewWording(section_version=version, wording=wording))
    return tuple(matched), len(stored) - len(matched)


def _stamped(rows: StageRows, now: datetime) -> StageRows:
    return StageRows(
        refs=tuple(ref.evolve(created_at=now, updated_at=now) for ref in rows.refs),
        chunks=tuple(chunk.evolve(created_at=now, updated_at=now) for chunk in rows.chunks),
    )


def _input_hash(command: IngestStatute, stages: Sequence[BackfillStage]) -> Sha256Hex:
    """The history and the stages run; the chunk format isn't in it (the stage knows it), so
    the event's counts tell a new format's backfill from a repeat."""
    canonical = json.dumps(
        {"ingest": input_hash(command), "stages": [backfill.name for backfill in stages]}
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


async def _matched(
    corpus: CorpusRepository, command: IngestStatute
) -> tuple[tuple[NewWording, ...], int, int]:
    """(matched, not in the history, stored) for the statute and language."""
    document = await corpus.get_document(command.statute_id)
    if document is None:
        return (), 0, 0
    keys = {s.id: s.section_key for s in await corpus.legal_sections(document.id)}
    stored = await corpus.section_versions(document.id, command.language)
    matched, unmatched = match_history(stored, keys, command)
    return matched, unmatched, len(stored)


async def backfill_stages(
    session_factory: async_sessionmaker[AsyncSession],
    command: IngestStatute,
    *,
    actor: Actor,
    stages: Sequence[BackfillStage],
    clock: Clock | None = None,
    correlation_id: UUID | None = None,
) -> BackfillOutcome:
    """Write the stages' missing rows for one statute in one language; everything or nothing,
    one event either way. Only a system job writes the corpus (AGENTS.md rule 3)."""
    if actor.kind is not ActorKind.SYSTEM:
        raise CorpusActorError(f"{COMMAND} is for system jobs, not {actor.kind}")
    now = (clock or SystemClock()).now()
    async with session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        matched, unmatched, stored = await _matched(corpus, command)
        counts = {
            "section_versions_stored": stored,
            "section_versions_not_in_history": unmatched,
            "refs_new": 0,
            "chunks_new": 0,
        }
        ids = [item.section_version.id for item in matched]
        for backfill in stages:
            present = await backfill.has_rows(corpus, ids)
            missing = tuple(item for item in matched if item.section_version.id not in present)
            counts[f"{backfill.name}_section_versions"] = len(missing)
            if not missing:
                continue
            rows = _stamped(await backfill.stage(command, missing), now)
            for ref in rows.refs:
                await corpus.add_ref(ref)
            for chunk in rows.chunks:
                await corpus.add_chunk(chunk)
            counts["refs_new"] += len(rows.refs)
            counts["chunks_new"] += len(rows.chunks)
        event = CorpusEvent(
            id=new_id(),
            command=COMMAND,
            actor_kind=actor.kind,
            actor_id=actor.id,
            input_hash=_input_hash(command, stages),
            result=counts,
            correlation_id=correlation_id or new_id(),
            created_at=now,
        )
        await corpus.add_event(event)
    return BackfillOutcome(event_id=event.id, counts=counts)
