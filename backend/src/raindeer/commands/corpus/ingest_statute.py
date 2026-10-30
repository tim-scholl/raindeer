"""`ingest_statute`: one statute in one language into the corpus, in one transaction (ADR-0020).

The sync (`corpus/ingest.py`) fetches, stores and parses the versions and builds their history,
both languages together for the cross-language flags; this command writes what is new or
changed, and is the only writer of the corpus tables besides `seed_parameters` (5.11):
- the legal document, from the registry `corpus/statutes.py`, once;
- the versions whose `source_hash` isn't stored yet;
- the sections, new section versions and their sources (a source per version showing them);
- changed validity, flags and `superseded_at` on stored wordings. A wording that lost a same-day
  tie, or that no current version shows any more (a text Finlex corrected), is superseded; its
  row stays for citations;
- the rows the stages return for the new wordings (references 5.8, chunks 5.9);
- one `corpus_events` row with the counts, also when nothing changed.

`plan_ingest` is the pure part: stored rows and the input in, the rows to write out.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock, SystemClock
from raindeer.corpus.history import HistoricalWording, StatuteHistory, WordingId
from raindeer.corpus.statutes import get_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    Chunk,
    CorpusEvent,
    Language,
    LegalDocument,
    LegalSection,
    LegalVersion,
    NonEmptyText,
    SectionRef,
    SectionVersion,
    SectionVersionSource,
    Sha256Hex,
    StatuteId,
    VersionNumber,
)
from raindeer.domain.ids import new_id

COMMAND = "ingest_statute"


class CorpusActorError(PermissionError):
    """A corpus command was called by an actor other than a system job."""


class FetchedVersion(DomainModel):
    """One consolidated version as the sync fetched it and stored its XML."""

    version_number: VersionNumber
    date_consolidated: date | None
    source_hash: Sha256Hex
    snapshot_key: NonEmptyText
    fetched_at: AwareDatetime


class IngestStatute(DomainModel):
    """Every version Finlex lists for one statute in one language, and their history."""

    statute_id: StatuteId
    language: Language
    versions: tuple[FetchedVersion, ...]
    history: StatuteHistory

    @model_validator(mode="after")
    def _one_history_of_these_versions(self) -> Self:
        if (self.history.statute_id, self.history.language) != (self.statute_id, self.language):
            raise ValueError("the history is of another statute or language")
        numbers = [version.version_number for version in self.versions]
        if not numbers or len(set(numbers)) != len(numbers):
            raise ValueError("versions are missing or one is given twice")
        shown = {s.version_number for w in self.history.wordings for s in w.sources}
        if not shown <= set(numbers):
            raise ValueError(
                f"the history cites versions not given: {sorted(shown - set(numbers))}"
            )
        return self


class NewWording(DomainModel):
    """A section version this run adds, with the history's wording it was made from."""

    section_version: SectionVersion
    wording: HistoricalWording


class StageRows(DomainModel):
    """What an ingest stage adds for the new wordings, written in the command's transaction."""

    refs: tuple[SectionRef, ...] = ()
    chunks: tuple[Chunk, ...] = ()


# An ingest stage (5.8 references, 5.9 chunks): the input and the new wordings in, rows out.
type Stage = Callable[[IngestStatute, tuple[NewWording, ...]], Awaitable[StageRows]]


class Validity(DomainModel):
    """What a later version may change on a stored wording, for the run report."""

    valid_from: date
    valid_to: date | None
    validity_uncertain: bool
    temporary: bool
    superseded: bool
    chapter_heading: str | None

    @classmethod
    def of(cls, version: SectionVersion) -> Self:
        return cls(
            valid_from=version.valid_from,
            valid_to=version.valid_to,
            validity_uncertain=version.validity_uncertain,
            temporary=version.temporary,
            superseded=version.superseded_at is not None,
            chapter_heading=version.chapter_heading,
        )


class WordingChange(DomainModel):
    id: WordingId
    before: Validity
    after: Validity


class IngestOutcome(DomainModel):
    event_id: UUID
    counts: Mapping[str, int]
    new: tuple[WordingId, ...]
    # Validity or flags changed; newly superseded wordings are in `superseded` instead.
    changed: tuple[WordingChange, ...]
    superseded: tuple[WordingChange, ...]


# --- The plan (pure) -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Stored:
    """The corpus rows of one statute in one language before the run."""

    document: LegalDocument | None = None
    versions: Sequence[LegalVersion] = ()
    sections: Sequence[LegalSection] = ()
    wordings: Sequence[SectionVersion] = ()
    sources: frozenset[tuple[UUID, UUID]] = frozenset()


@dataclass(frozen=True)
class IngestPlan:
    document: LegalDocument
    add_document: bool
    versions: tuple[LegalVersion, ...] = ()
    sections: tuple[LegalSection, ...] = ()
    new: tuple[NewWording, ...] = ()
    # (stored, updated) pairs.
    updated: tuple[tuple[SectionVersion, SectionVersion], ...] = ()
    sources: tuple[SectionVersionSource, ...] = ()
    keys: Mapping[UUID, str] = field(default_factory=dict)

    def wording_id(self, version: SectionVersion) -> WordingId:
        return WordingId(
            key=self.keys[version.section_id],
            original_version=version.original_version,
            content_hash=version.content_hash,
        )

    def changes(self) -> tuple[tuple[WordingChange, ...], tuple[WordingChange, ...]]:
        """(changed, newly superseded) wordings."""
        changed: list[WordingChange] = []
        superseded: list[WordingChange] = []
        for before, after in self.updated:
            change = WordingChange(
                id=self.wording_id(before), before=Validity.of(before), after=Validity.of(after)
            )
            newly = before.superseded_at is None and after.superseded_at is not None
            (superseded if newly else changed).append(change)
        return tuple(changed), tuple(superseded)


def _document(statute_id: StatuteId, now: datetime) -> LegalDocument:
    statute = get_statute(statute_id)
    return LegalDocument(
        id=new_id(),
        created_at=now,
        updated_at=now,
        statute_id=statute.statute_id,
        type=statute.type,
        titles=statute.titles,
        benefit_tags=statute.benefit_tags,
    )


def _superseded_at(
    wording: HistoricalWording, stored: SectionVersion | None, now: datetime
) -> datetime | None:
    if wording.superseded_by is None:
        return None
    # Keep the time a stored row was first superseded.
    return stored.superseded_at if stored is not None and stored.superseded_at else now


def _new_section_version(
    wording: HistoricalWording, section_id: UUID, language: Language, now: datetime
) -> SectionVersion:
    return SectionVersion(
        id=new_id(),
        created_at=now,
        updated_at=now,
        section_id=section_id,
        language=language,
        original_version=wording.id.original_version,
        heading=wording.heading,
        chapter_heading=wording.chapter_heading,
        subsections=wording.subsections,
        content_hash=wording.id.content_hash,
        valid_from=wording.valid_from,
        valid_to=wording.valid_to,
        validity_uncertain=wording.validity_uncertain,
        temporary=wording.temporary,
        repealed=wording.repealed,
        superseded_at=_superseded_at(wording, None, now),
    )


def _updated(stored: SectionVersion, wording: HistoricalWording, now: datetime) -> SectionVersion:
    """`stored` with the history's validity and flags; `stored` itself when nothing changed."""
    values = {
        "valid_from": wording.valid_from,
        "valid_to": wording.valid_to,
        "validity_uncertain": wording.validity_uncertain,
        "temporary": wording.temporary,
        "superseded_at": _superseded_at(wording, stored, now),
        # Context, outside the content hash: a renamed chapter keeps its wordings.
        "chapter_heading": wording.chapter_heading,
    }
    if all(getattr(stored, name) == value for name, value in values.items()):
        return stored
    return stored.evolve(updated_at=now, **values)


def plan_ingest(stored: Stored, command: IngestStatute, now: datetime) -> IngestPlan:
    """The rows to write so the corpus holds `command`'s versions and history."""
    document = stored.document or _document(command.statute_id, now)

    version_ids = {version.source_hash: version.id for version in stored.versions}
    versions: list[LegalVersion] = []
    for fetched in command.versions:
        if fetched.source_hash in version_ids:
            continue
        version = LegalVersion(
            id=new_id(),
            created_at=now,
            updated_at=now,
            document_id=document.id,
            language=command.language,
            **fetched.model_dump(),
        )
        versions.append(version)
        version_ids[fetched.source_hash] = version.id
    id_of_number = {v.version_number: version_ids[v.source_hash] for v in command.versions}

    section_ids = {section.section_key: section.id for section in stored.sections}
    sections: list[LegalSection] = []
    for wording in command.history.wordings:
        if wording.id.key not in section_ids:
            section = LegalSection(
                id=new_id(),
                created_at=now,
                updated_at=now,
                document_id=document.id,
                section_key=wording.id.key,
                label=wording.label,
            )
            sections.append(section)
            section_ids[wording.id.key] = section.id
    keys = {section_id: key for key, section_id in section_ids.items()}

    by_identity = {
        (version.section_id, version.original_version, version.content_hash): version
        for version in stored.wordings
    }
    new: list[NewWording] = []
    updated: list[tuple[SectionVersion, SectionVersion]] = []
    sources: list[SectionVersionSource] = []
    in_history: set[UUID] = set()
    for wording in command.history.wordings:
        section_id = section_ids[wording.id.key]
        found = by_identity.get((section_id, wording.id.original_version, wording.id.content_hash))
        if found is None:
            row = _new_section_version(wording, section_id, command.language, now)
            new.append(NewWording(section_version=row, wording=wording))
        else:
            row = _updated(found, wording, now)
            if row is not found:
                updated.append((found, row))
        in_history.add(row.id)
        for source in wording.sources:
            pair = (row.id, id_of_number[source.version_number])
            if pair not in stored.sources:
                sources.append(
                    SectionVersionSource(
                        section_version_id=pair[0], legal_version_id=pair[1], eid=source.eid
                    )
                )
    # No current version shows these any more: Finlex replaced the text.
    for gone in stored.wordings:
        if gone.id not in in_history and gone.superseded_at is None:
            updated.append((gone, gone.evolve(superseded_at=now, updated_at=now)))

    return IngestPlan(
        document=document,
        add_document=stored.document is None,
        versions=tuple(versions),
        sections=tuple(sections),
        new=tuple(new),
        updated=tuple(updated),
        sources=tuple(sources),
        keys=keys,
    )


def input_hash(command: IngestStatute) -> Sha256Hex:
    """SHA-256 of the versions and the history's wordings with their validity, in a stable
    order (`model_dump_json` would follow set order, which varies between processes)."""
    wordings = sorted(
        [
            wording.id.key,
            wording.id.original_version,
            wording.id.content_hash,
            str(wording.valid_from),
            str(wording.valid_to),
            wording.validity_uncertain,
            wording.temporary,
            wording.superseded_by is not None,
            wording.chapter_heading,
        ]
        for wording in command.history.wordings
    )
    canonical = json.dumps(
        {
            "statute_id": command.statute_id,
            "language": command.language.value,
            "versions": sorted([v.version_number, v.source_hash] for v in command.versions),
            "wordings": wordings,
        }
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _counts(plan: IngestPlan, rows: Sequence[StageRows]) -> dict[str, int]:
    changed, superseded = plan.changes()
    return {
        "documents_new": int(plan.add_document),
        "versions_new": len(plan.versions),
        "sections_new": len(plan.sections),
        "section_versions_new": len(plan.new),
        "section_versions_changed": len(changed),
        "section_versions_superseded": len(superseded),
        "sources_new": len(plan.sources),
        "refs_new": sum(len(r.refs) for r in rows),
        "chunks_new": sum(len(r.chunks) for r in rows),
    }


# --- The command ---------------------------------------------------------------------------------


async def _stored(corpus: CorpusRepository, command: IngestStatute) -> Stored:
    document = await corpus.get_document(command.statute_id)
    if document is None:
        return Stored()
    return Stored(
        document=document,
        versions=await corpus.legal_versions(document.id, command.language),
        sections=await corpus.legal_sections(document.id),
        wordings=await corpus.section_versions(document.id, command.language),
        sources=frozenset(await corpus.source_pairs(document.id, command.language)),
    )


async def _write(corpus: CorpusRepository, plan: IngestPlan, rows: Sequence[StageRows]) -> None:
    if plan.add_document:
        await corpus.add_document(plan.document)
    for version in plan.versions:
        await corpus.add_version(version)
    for section in plan.sections:
        await corpus.add_section(section)
    await corpus.add_section_versions([new.section_version for new in plan.new])
    for _, updated in plan.updated:
        await corpus.update_section_version(updated)
    await corpus.add_sources(plan.sources)
    for stage_rows in rows:
        for ref in stage_rows.refs:
            await corpus.add_ref(ref)
        for chunk in stage_rows.chunks:
            await corpus.add_chunk(chunk)


async def ingest_statute(
    session_factory: async_sessionmaker[AsyncSession],
    command: IngestStatute,
    *,
    actor: Actor,
    stages: Sequence[Stage] = (),
    clock: Clock | None = None,
    correlation_id: UUID | None = None,
) -> IngestOutcome:
    """Write one statute in one language; everything or nothing, one event either way. Only a
    system job writes the corpus: an agent or a user never does (AGENTS.md rule 3)."""
    if actor.kind is not ActorKind.SYSTEM:
        raise CorpusActorError(f"{COMMAND} is for system jobs, not {actor.kind}")
    now = (clock or SystemClock()).now()
    async with session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        plan = plan_ingest(await _stored(corpus, command), command, now)
        rows = [await stage(command, plan.new) for stage in stages]
        await _write(corpus, plan, rows)
        counts = _counts(plan, rows)
        event = CorpusEvent(
            id=new_id(),
            command=COMMAND,
            actor_kind=actor.kind,
            actor_id=actor.id,
            input_hash=input_hash(command),
            result=counts,
            correlation_id=correlation_id or new_id(),
            created_at=now,
        )
        await corpus.add_event(event)
    changed, superseded = plan.changes()
    return IngestOutcome(
        event_id=event.id,
        counts=counts,
        new=tuple(new.wording.id for new in plan.new),
        changed=changed,
        superseded=superseded,
    )
