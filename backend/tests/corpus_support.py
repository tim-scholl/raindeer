"""Seeding the legal corpus in tests: a statute from the registry, a section and its wordings;
hand-built parsed versions for the history and the corpus commands.

Every text is marked TEST (AGENTS.md rule 5); the statutes themselves are real and public.
"""

import hashlib
from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands.corpus.seed_parameters import CorpusSourceEntry, load_seed
from raindeer.corpus.akn import Amendment, ParsedSection, ParsedStatute
from raindeer.corpus.statutes import get_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    LegalDocument,
    LegalSection,
    Parameter,
    ParameterSource,
    SectionVersion,
    statute_of_version,
)
from raindeer.domain.ids import new_id

SEEDED_AT = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)


def content_hash(subsections: tuple[str, ...]) -> str:
    return hashlib.sha256("\n".join(subsections).encode()).hexdigest()


async def seed_document(session: AsyncSession, statute_id: str = "938/2014") -> LegalDocument:
    """The statute's `legal_documents` row, added once."""
    corpus = CorpusRepository(session)
    existing = await corpus.get_document(statute_id)
    if existing is not None:
        return existing
    statute = get_statute(statute_id)
    document = LegalDocument(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        statute_id=statute.statute_id,
        type=statute.type,
        titles=statute.titles,
        benefit_tags=statute.benefit_tags,
    )
    await corpus.add_document(document)
    return document


async def seed_section(
    session: AsyncSession, statute_id: str = "938/2014", key: str = "38", label: str = "38 §"
) -> LegalSection:
    """The section's `legal_sections` row, added once."""
    corpus = CorpusRepository(session)
    document = await seed_document(session, statute_id)
    existing = await corpus.get_legal_section(document.id, key)
    if existing is not None:
        return existing
    section = LegalSection(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        document_id=document.id,
        section_key=key,
        label=label,
    )
    await corpus.add_section(section)
    return section


async def seed_section_version(
    session: AsyncSession,
    statute_id: str = "938/2014",
    key: str = "38",
    *,
    language: Language = Language.FIN,
    original_version: str = "20240836",
    subsections: tuple[str, ...] = ("TEST momentti.",),
    valid_from: date = date(2025, 1, 1),
    valid_to: date | None = None,
    temporary: bool = False,
    superseded_at: datetime | None = None,
    repealed: bool = False,
) -> SectionVersion:
    """One wording of a section, with its document and section if they aren't there yet."""
    section = await seed_section(session, statute_id, key, f"{key} §")
    version = SectionVersion(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        section_id=section.id,
        language=language,
        original_version=original_version,
        heading="TEST otsikko",
        chapter_heading=None,
        subsections=subsections,
        content_hash=content_hash(subsections),
        valid_from=valid_from,
        valid_to=valid_to,
        temporary=temporary,
        superseded_at=superseded_at,
        repealed=repealed,
    )
    await CorpusRepository(session).add_section_version(version)
    return version


async def citable_section_version(session: AsyncSession) -> SectionVersion:
    """One section version for citations to point at (the foreign key, migration 0007): added
    once per transaction, so seeding several users reuses it."""
    found = await CorpusRepository(session).section_version_in_force(
        "434/2003", "1", Language.FIN, date(2026, 1, 1)
    )
    if found is not None:
        return found
    return await seed_section_version(
        session,
        "434/2003",
        "1",
        original_version="original",
        subsections=("TEST citable section.",),
        valid_from=date(2004, 1, 1),
    )


async def seed_rule_parameters(session: AsyncSession) -> None:
    """D12's reviewed rows (`corpus/parameters.yaml`) as `seed_parameters` stores them, for the
    rules (task 6.7). Corpus sources point at the citable TEST section version: citations
    aren't what the tests using this check."""
    cited = await citable_section_version(session)
    corpus = CorpusRepository(session)
    for entry in load_seed().parameters:
        source: ParameterSource
        if isinstance(entry.source, CorpusSourceEntry):
            source = CorpusParameterSource(section_version_id=cited.id)
        else:
            source = ExternalParameterSource.model_validate(
                entry.source.model_dump(exclude={"under"})
            )
        await corpus.add_parameter(
            Parameter(
                id=new_id(),
                created_at=SEEDED_AT,
                updated_at=SEEDED_AT,
                name=entry.name,
                value=entry.value,
                unit=entry.unit,
                valid_from=entry.valid_from,
                valid_to=entry.valid_to,
                source=source,
                source_quote=entry.quote,
                reviewed_by=entry.reviewed_by,
                reviewed_on=entry.reviewed_on,
                notes=None,
            )
        )


# --- Hand-built parsed versions (TEST texts) -----------------------------------------------------

ENACTED = date(2015, 1, 1)


def parsed_section(
    key: str = "1",
    text: str = "TEST wording",
    original_version: str = "original",
    parts: Sequence[str] = (),
) -> ParsedSection:
    return ParsedSection(
        key=key,
        label=f"{key} §",
        eid=f"sec_{key}",
        original_version=original_version,
        part_versions=frozenset(parts),
        chapter_label=None,
        chapter_heading=None,
        heading="TEST heading",
        subsections=(text,),
        refs=(),
        notes=(),
    )


def amendment(version: str, in_force: date) -> Amendment:
    return Amendment(
        statute_id=statute_of_version(version),
        version_number=version,
        entry_into_force=in_force,
        in_force_until=None,
        entry_into_force_note=None,
        note=None,
    )


def parsed_version(
    number: str,
    sections: Sequence[ParsedSection],
    amended_by: Sequence[Amendment] = (),
    statute_id: str = "938/2014",
    language: Language = Language.FIN,
) -> ParsedStatute:
    return ParsedStatute(
        statute_id=statute_id,
        title="TEST act",
        language=language,
        version_number=number,
        date_consolidated=None,
        entry_into_force=ENACTED,
        entry_into_force_note=None,
        amended_by=tuple(amended_by),
        repeals=(),
        numbered_by_chapter=False,
        sections=tuple(sections),
    )
