"""The legal corpus tables (ADR-0020, ADR-0021): public data, not scoped to a user.

Writes are for the corpus commands only (`commands/corpus/`, task 5.7); tests may seed through
them. Reads serve the corpus tools (`corpus/tools.py`, task 5.10), the search's stages among them.

A wording is served on a day when it isn't superseded and is in force then, and a permanent
wording only while no temporary wording of its section and language is (ADR-0020 amendment
2026-10-27: a temporary wording overlays the permanent one).
"""

from array import array
from collections.abc import Collection, Sequence
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    FromClause,
    Select,
    Table,
    Text,
    and_,
    cast,
    exists,
    func,
    insert,
    literal,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import REGCONFIG, TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.codec import to_json_value
from raindeer.db.models import Base
from raindeer.db.repositories._base import NotFoundError, plain
from raindeer.domain.corpus import (
    BenefitTag,
    Chunk,
    CorpusEvent,
    Language,
    LegalDocument,
    LegalSection,
    LegalVersion,
    LocatedSection,
    Parameter,
    ParameterSourceKind,
    SectionRef,
    SectionVersion,
    SectionVersionSource,
    ServedParameter,
    StatuteId,
)

_documents = Base.metadata.tables["legal_documents"]
_versions = Base.metadata.tables["legal_versions"]
_sections = Base.metadata.tables["legal_sections"]
_section_versions = Base.metadata.tables["section_versions"]
_sources = Base.metadata.tables["section_version_sources"]
_refs = Base.metadata.tables["section_refs"]
_chunks = Base.metadata.tables["chunks"]
_parameters = Base.metadata.tables["parameters"]
_events = Base.metadata.tables["corpus_events"]

# What a later version may change on a stored wording (ADR-0020); text and identity never. The
# chapter heading is context, outside the content hash, so it follows the newest version.
_MUTABLE_SECTION_VERSION_COLUMNS = (
    "chapter_heading",
    "valid_from",
    "valid_to",
    "validity_uncertain",
    "temporary",
    "repealed",
    "superseded_at",
    "updated_at",
)


# Postgres's text search configuration per language; must match `chunks.tsv`
# (`TSV_EXPRESSION` in `db/models/corpus.py`, migration 0007).
_TS_CONFIG = {Language.FIN: "finnish", Language.SWE: "swedish"}


def _in_force(table: FromClause, as_of: date) -> ColumnElement[bool]:
    return and_(
        table.c.valid_from <= as_of,
        or_(table.c.valid_to.is_(None), table.c.valid_to > as_of),
    )


def _served_on(as_of: date) -> ColumnElement[bool]:
    """`section_versions` rows served on `as_of` (module docstring)."""
    overlay = _section_versions.alias("overlay")
    temporary_in_force = exists().where(
        overlay.c.section_id == _section_versions.c.section_id,
        overlay.c.language == _section_versions.c.language,
        overlay.c.temporary.is_(True),
        overlay.c.superseded_at.is_(None),
        _in_force(overlay, as_of),
    )
    return and_(
        _section_versions.c.superseded_at.is_(None),
        _in_force(_section_versions, as_of),
        or_(_section_versions.c.temporary.is_(True), ~temporary_in_force),
    )


def _search_filters(
    language: Language,
    as_of: date,
    chunk_format: str,
    statutes: Collection[StatuteId] | None,
    benefit: BenefitTag | None,
) -> list[ColumnElement[bool]]:
    filters = [
        _chunks.c.language == language.value,
        _chunks.c.chunk_format == chunk_format,
        _served_on(as_of),
    ]
    if statutes is not None:
        filters.append(_documents.c.statute_id.in_(sorted(statutes)))
    if benefit is not None:
        filters.append(_documents.c.benefit_tags.contains([benefit.value]))
    return filters


def _row(obj: Any, *, json_columns: frozenset[str] = frozenset()) -> dict[str, Any]:
    values = {name: getattr(obj, name) for name in type(obj).model_fields}
    return {k: to_json_value(v) if k in json_columns else plain(v) for k, v in values.items()}


def _document_row(document: LegalDocument) -> dict[str, Any]:
    values = _row(document)
    titles = values.pop("titles")
    values["title_fin"] = titles[Language.FIN]
    values["title_swe"] = titles[Language.SWE]
    values["benefit_tags"] = sorted(tag.value for tag in document.benefit_tags)
    return values


def _document(row: dict[str, Any]) -> LegalDocument:
    row["titles"] = {Language.FIN: row.pop("title_fin"), Language.SWE: row.pop("title_swe")}
    return LegalDocument.model_validate(row)


# The external source's fields as columns (migration 0011); a corpus source has none of them.
_EXTERNAL_SOURCE_COLUMNS = {
    "title": "source_title",
    "url": "source_url",
    "published": "source_published",
    "read_on": "source_read_on",
    "snapshot": "source_snapshot",
}


def _parameter_row(parameter: Parameter) -> dict[str, Any]:
    values = _row(parameter)
    source = values.pop("source")
    values["source_kind"] = source.kind.value
    values["source_section_version_id"] = getattr(source, "section_version_id", None)
    for field, column in _EXTERNAL_SOURCE_COLUMNS.items():
        values[column] = getattr(source, field, None)
    return values


def _parameter(row: dict[str, Any]) -> Parameter:
    kind = row.pop("source_kind")
    section_version_id = row.pop("source_section_version_id")
    external = {field: row.pop(column) for field, column in _EXTERNAL_SOURCE_COLUMNS.items()}
    if kind == ParameterSourceKind.CORPUS:
        row["source"] = {"kind": kind, "section_version_id": section_version_id}
    else:
        row["source"] = {"kind": kind, **external}
    return Parameter.model_validate(row)


def _chunk_row(chunk: Chunk) -> dict[str, Any]:
    values = _row(chunk)
    values["embedding"] = None if chunk.embedding is None else list(chunk.embedding)
    return values


def _chunk(row: dict[str, Any]) -> Chunk:
    row.pop("tsv")
    if row["embedding"] is not None:
        # pgvector stores float32 and prints its shortest text form; read back the stored
        # float32 values exactly rather than the doubles that text parses to.
        row["embedding"] = tuple(array("f", row["embedding"]))
    return Chunk.model_validate(row)


class CorpusRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # Writes: corpus commands only.

    async def add_document(self, document: LegalDocument) -> None:
        await self._insert(_documents, _document_row(document))

    async def add_version(self, version: LegalVersion) -> None:
        await self._insert(_versions, _row(version))

    async def add_section(self, section: LegalSection) -> None:
        await self._insert(_sections, _row(section))

    async def add_section_version(self, version: SectionVersion) -> None:
        await self._insert(
            _section_versions, _row(version, json_columns=frozenset({"subsections"}))
        )

    async def add_section_versions(self, versions: Sequence[SectionVersion]) -> None:
        """Many rows in one statement; a statute's first sync adds hundreds."""
        await self._insert_many(
            _section_versions,
            [_row(version, json_columns=frozenset({"subsections"})) for version in versions],
        )

    async def update_section_version(self, version: SectionVersion) -> None:
        """Store `version`'s validity, flags, `superseded_at` and chapter heading; its text is
        never rewritten.

        Raises NotFoundError if there is no such row."""
        row = _row(version)
        values = {column: row[column] for column in _MUTABLE_SECTION_VERSION_COLUMNS}
        result = await self._session.execute(
            update(_section_versions)
            .where(_section_versions.c.id == version.id)
            .values(values)
            .returning(_section_versions.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no section version {version.id}")

    async def add_source(self, source: SectionVersionSource) -> None:
        await self._insert(_sources, _row(source))

    async def add_sources(self, sources: Sequence[SectionVersionSource]) -> None:
        await self._insert_many(_sources, [_row(source) for source in sources])

    async def add_ref(self, ref: SectionRef) -> None:
        await self._insert(_refs, _row(ref))

    async def add_chunk(self, chunk: Chunk) -> None:
        await self._insert(_chunks, _chunk_row(chunk))

    async def update_chunk_embedding(self, chunk: Chunk) -> None:
        """Store `chunk`'s vector, `embed_model` and `updated_at`; its text never changes.

        Raises NotFoundError if there is no such row."""
        result = await self._session.execute(
            update(_chunks)
            .where(_chunks.c.id == chunk.id)
            .values(
                {
                    name: value
                    for name, value in _chunk_row(chunk).items()
                    if name in ("embedding", "embed_model", "updated_at")
                }
            )
            .returning(_chunks.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no chunk {chunk.id}")

    async def add_parameter(self, parameter: Parameter) -> None:
        await self._insert(_parameters, _parameter_row(parameter))

    async def update_parameter(self, parameter: Parameter) -> None:
        """Store everything of `parameter` but its id and `created_at`; `seed_parameters` updates
        a row by name and period.

        Raises NotFoundError if there is no such row."""
        values = _parameter_row(parameter)
        del values["id"], values["created_at"]
        result = await self._session.execute(
            update(_parameters)
            .where(_parameters.c.id == parameter.id)
            .values(values)
            .returning(_parameters.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no parameter {parameter.id}")

    async def add_event(self, event: CorpusEvent) -> None:
        await self._insert(_events, _row(event, json_columns=frozenset({"result"})))

    # Reads.

    async def get_document(self, statute_id: StatuteId) -> LegalDocument | None:
        row = await self._one(select(_documents).where(_documents.c.statute_id == statute_id))
        return None if row is None else _document(row)

    async def has_source_hash(self, source_hash: str) -> bool:
        """Whether a fetched version with this XML is stored; the sync skips it (ADR-0020)."""
        statement = select(exists().where(_versions.c.source_hash == source_hash))
        return bool((await self._session.execute(statement)).scalar_one())

    async def legal_versions(self, document_id: UUID, language: Language) -> list[LegalVersion]:
        """Every fetched version of a statute in one language, a republished one included."""
        statement = (
            select(_versions)
            .where(_versions.c.document_id == document_id, _versions.c.language == language.value)
            .order_by(_versions.c.version_number, _versions.c.fetched_at)
        )
        return [LegalVersion.model_validate(row) for row in await self._all(statement)]

    async def legal_sections(self, document_id: UUID) -> list[LegalSection]:
        statement = (
            select(_sections)
            .where(_sections.c.document_id == document_id)
            .order_by(_sections.c.section_key)
        )
        return [LegalSection.model_validate(row) for row in await self._all(statement)]

    async def source_pairs(self, document_id: UUID, language: Language) -> set[tuple[UUID, UUID]]:
        """(section version, legal version) of every stored source of a statute in one language."""
        statement = (
            select(_sources.c.section_version_id, _sources.c.legal_version_id)
            .join(_versions, _versions.c.id == _sources.c.legal_version_id)
            .where(_versions.c.document_id == document_id, _versions.c.language == language.value)
        )
        rows = (await self._session.execute(statement)).all()
        return {(row.section_version_id, row.legal_version_id) for row in rows}

    async def get_legal_section(self, document_id: UUID, section_key: str) -> LegalSection | None:
        """A section's identity; the wording in force is `section_version_in_force`."""
        row = await self._one(
            select(_sections).where(
                _sections.c.document_id == document_id, _sections.c.section_key == section_key
            )
        )
        return None if row is None else LegalSection.model_validate(row)

    async def get_section_version(self, id: UUID) -> SectionVersion | None:
        row = await self._one(select(_section_versions).where(_section_versions.c.id == id))
        return None if row is None else SectionVersion.model_validate(row)

    async def section_versions(self, document_id: UUID, language: Language) -> list[SectionVersion]:
        """Every stored wording of a statute in one language, superseded ones included."""
        statement = (
            select(_section_versions)
            .join(_sections, _sections.c.id == _section_versions.c.section_id)
            .where(
                _sections.c.document_id == document_id,
                _section_versions.c.language == language.value,
            )
            .order_by(_section_versions.c.id)
        )
        return [SectionVersion.model_validate(row) for row in await self._all(statement)]

    async def versions_of_section(
        self, section_id: UUID, language: Language
    ) -> list[SectionVersion]:
        """Every stored wording of one section in one language, superseded ones included, by
        `valid_from` (then id, so the order is stable)."""
        statement = (
            select(_section_versions)
            .where(
                _section_versions.c.section_id == section_id,
                _section_versions.c.language == language.value,
            )
            .order_by(_section_versions.c.valid_from, _section_versions.c.id)
        )
        return [SectionVersion.model_validate(row) for row in await self._all(statement)]

    async def section_version_in_force(
        self, statute_id: StatuteId, section_key: str, language: Language, as_of: date
    ) -> SectionVersion | None:
        """The wording of a section served on `as_of`: a temporary one running then, else the
        permanent one; never a superseded one. None if there is none (`get_section` tells
        `not_covered` from not found).

        Raises MultipleResultsFound if two permanent or two temporary wordings overlap: the
        database doesn't prevent it, the history (task 5.4) must, and an overlap is a bug to
        surface, not to pick from."""
        statement = (
            select(_section_versions)
            .join(_sections, _sections.c.id == _section_versions.c.section_id)
            .join(_documents, _documents.c.id == _sections.c.document_id)
            .where(
                _documents.c.statute_id == statute_id,
                _sections.c.section_key == section_key,
                _section_versions.c.language == language.value,
                _served_on(as_of),
            )
        )
        row = await self._one(statement)
        return None if row is None else SectionVersion.model_validate(row)

    async def stored_wordings(
        self, sections: Collection[tuple[StatuteId, str]], language: Language
    ) -> dict[tuple[StatuteId, str], list[SectionVersion]]:
        """Every wording of these sections in the language that isn't superseded, in one query,
        by (statute, section key). The caller picks the one in force on a day, as
        `section_version_in_force` does for one section; sections without a wording are absent."""
        pairs = sorted(set(sections))
        if not pairs:
            return {}
        statement = (
            select(
                _section_versions,
                _documents.c.statute_id.label("located_statute_id"),
                _sections.c.section_key.label("located_section_key"),
            )
            .join(_sections, _sections.c.id == _section_versions.c.section_id)
            .join(_documents, _documents.c.id == _sections.c.document_id)
            .where(
                tuple_(_documents.c.statute_id, _sections.c.section_key).in_(pairs),
                _section_versions.c.language == language.value,
                _section_versions.c.superseded_at.is_(None),
            )
            .order_by(_section_versions.c.id)
        )
        found: dict[tuple[StatuteId, str], list[SectionVersion]] = {}
        for row in await self._all(statement):
            key = (row.pop("located_statute_id"), row.pop("located_section_key"))
            found.setdefault(key, []).append(SectionVersion.model_validate(row))
        return found

    async def has_wording(
        self, statute_id: StatuteId, section_key: str, language: Language
    ) -> bool:
        """Whether the section has a wording in the language that isn't superseded, on any day."""
        statement = select(
            exists().where(
                _sections.c.id == _section_versions.c.section_id,
                _documents.c.id == _sections.c.document_id,
                _documents.c.statute_id == statute_id,
                _sections.c.section_key == section_key,
                _section_versions.c.language == language.value,
                _section_versions.c.superseded_at.is_(None),
            )
        )
        return bool((await self._session.execute(statement)).scalar_one())

    async def located(self, ids: Collection[UUID]) -> dict[UUID, LocatedSection]:
        """These section versions with their statute and section, superseded ones included."""
        if not ids:
            return {}
        statement = (
            select(
                _section_versions,
                _documents.c.statute_id.label("located_statute_id"),
                _sections.c.section_key.label("located_section_key"),
                _sections.c.label.label("located_label"),
            )
            .join(_sections, _sections.c.id == _section_versions.c.section_id)
            .join(_documents, _documents.c.id == _sections.c.document_id)
            .where(_section_versions.c.id.in_(sorted(ids)))
        )
        found: dict[UUID, LocatedSection] = {}
        for row in await self._all(statement):
            located = LocatedSection(
                statute_id=row.pop("located_statute_id"),
                section_key=row.pop("located_section_key"),
                label=row.pop("located_label"),
                section_version=SectionVersion.model_validate(row),
            )
            found[located.section_version.id] = located
        return found

    async def newest_source(self, section_version_id: UUID) -> tuple[LegalVersion, str] | None:
        """The newest consolidated version showing this wording, with its `eId` there."""
        statement = (
            select(_versions, _sources.c.eid)
            .join(_sources, _sources.c.legal_version_id == _versions.c.id)
            .where(_sources.c.section_version_id == section_version_id)
            .order_by(_versions.c.version_number.desc(), _versions.c.fetched_at.desc())
            .limit(1)
        )
        row = await self._one(statement)
        if row is None:
            return None
        eid = row.pop("eid")
        return LegalVersion.model_validate(row), eid

    async def citing_section_versions(
        self, statute_id: StatuteId, section_key: str, language: Language, as_of: date
    ) -> list[UUID]:
        """The section versions served on `as_of` in `language` with a reference to this
        section, by id."""
        statement = (
            select(_section_versions.c.id)
            .join(_refs, _refs.c.from_section_version_id == _section_versions.c.id)
            .where(
                _refs.c.target_statute_id == statute_id,
                _refs.c.target_section_key == section_key,
                _section_versions.c.language == language.value,
                _served_on(as_of),
            )
            .distinct()
            .order_by(_section_versions.c.id)
        )
        return list((await self._session.execute(statement)).scalars())

    # Search stages (ADR-0021). Each ranks the section versions served on `as_of` at their
    # best chunk of `chunk_format`, best first, ties by id.

    async def query_lexemes(self, language: Language, query: str) -> list[str]:
        """The query's lexemes as the language's text search configuration makes them, the
        stop words dropped; sorted."""
        config = cast(literal(_TS_CONFIG[language]), REGCONFIG)
        statement = select(func.tsvector_to_array(func.to_tsvector(config, query)))
        return list((await self._session.execute(statement)).scalar_one())

    async def fts_candidates(
        self,
        tsquery: str,
        language: Language,
        as_of: date,
        chunk_format: str,
        *,
        statutes: Collection[StatuteId] | None = None,
        benefit: BenefitTag | None = None,
        limit: int,
    ) -> list[tuple[UUID, UUID]]:
        """(section version, chunk) matching `tsquery` (`to_tsquery` text whose lexemes are
        taken as they are), by `ts_rank_cd`."""
        query = cast(literal(tsquery, Text), TSQUERY)
        score = func.ts_rank_cd(_chunks.c.tsv, query)
        return await self._best_chunks(
            score.desc(),
            [
                _chunks.c.tsv.bool_op("@@")(query),
                *_search_filters(language, as_of, chunk_format, statutes, benefit),
            ],
            score,
            descending=True,
            limit=limit,
        )

    async def vector_candidates(
        self,
        vector: Sequence[float],
        language: Language,
        as_of: date,
        chunk_format: str,
        *,
        statutes: Collection[StatuteId] | None = None,
        benefit: BenefitTag | None = None,
        limit: int,
    ) -> list[tuple[UUID, UUID]]:
        """(section version, chunk) nearest to `vector` by cosine distance. An exact scan: the
        corpus is small (about 1,200 chunks), so the HNSW index isn't needed for the filters."""
        distance = _chunks.c.embedding.cosine_distance(list(vector))
        return await self._best_chunks(
            distance.asc(),
            [
                _chunks.c.embedding.is_not(None),
                *_search_filters(language, as_of, chunk_format, statutes, benefit),
            ],
            distance,
            descending=False,
            limit=limit,
        )

    async def chunk_texts(self, ids: Collection[UUID]) -> dict[UUID, str]:
        if not ids:
            return {}
        statement = select(_chunks.c.id, _chunks.c.text).where(_chunks.c.id.in_(sorted(ids)))
        return {row.id: row.text for row in (await self._session.execute(statement)).all()}

    async def sources_of(self, section_version_id: UUID) -> list[SectionVersionSource]:
        statement = (
            select(_sources)
            .where(_sources.c.section_version_id == section_version_id)
            .order_by(_sources.c.legal_version_id)
        )
        return [SectionVersionSource.model_validate(row) for row in await self._all(statement)]

    async def refs_from(self, section_version_id: UUID) -> list[SectionRef]:
        statement = (
            select(_refs)
            .where(_refs.c.from_section_version_id == section_version_id)
            .order_by(_refs.c.id)
        )
        return [SectionRef.model_validate(row) for row in await self._all(statement)]

    async def chunks_of(self, section_version_id: UUID) -> list[Chunk]:
        statement = (
            select(_chunks)
            .where(_chunks.c.section_version_id == section_version_id)
            .order_by(_chunks.c.chunk_format, _chunks.c.ordinal)
        )
        return [_chunk(row) for row in await self._all(statement)]

    async def section_versions_with_refs(self, ids: Collection[UUID]) -> set[UUID]:
        """Those of these section versions with at least one `section_refs` row (task 5.15)."""
        if not ids:
            return set()
        statement = (
            select(_refs.c.from_section_version_id)
            .where(_refs.c.from_section_version_id.in_(sorted(ids)))
            .distinct()
        )
        return set((await self._session.execute(statement)).scalars())

    async def section_versions_with_chunks(
        self, ids: Collection[UUID], chunk_format: str
    ) -> set[UUID]:
        """Those of these section versions with chunks of `chunk_format` (task 5.15)."""
        if not ids:
            return set()
        statement = (
            select(_chunks.c.section_version_id)
            .where(
                _chunks.c.section_version_id.in_(sorted(ids)),
                _chunks.c.chunk_format == chunk_format,
            )
            .distinct()
        )
        return set((await self._session.execute(statement)).scalars())

    async def chunks_to_embed(self, chunk_format: str, *, every: bool = False) -> list[Chunk]:
        """The chunks of a format without a vector, or with `every` all of them, by content
        hash."""
        statement = select(_chunks).where(_chunks.c.chunk_format == chunk_format)
        if not every:
            statement = statement.where(_chunks.c.embedding.is_(None))
        statement = statement.order_by(_chunks.c.content_hash, _chunks.c.id)
        return [_chunk(row) for row in await self._all(statement)]

    async def embedded_chunks(
        self, chunk_format: str, content_hashes: Collection[str]
    ) -> dict[str, Chunk]:
        """A chunk with a vector for each of these content hashes that has one."""
        if not content_hashes:
            return {}
        statement = (
            select(_chunks)
            .where(
                _chunks.c.chunk_format == chunk_format,
                _chunks.c.content_hash.in_(sorted(content_hashes)),
                _chunks.c.embedding.is_not(None),
            )
            .order_by(_chunks.c.content_hash, _chunks.c.id)
        )
        found: dict[str, Chunk] = {}
        for row in await self._all(statement):
            chunk = _chunk(row)
            found.setdefault(chunk.content_hash, chunk)
        return found

    async def reviewed_parameter(self, name: str, as_of: date) -> ServedParameter | None:
        """A parameter in force on `as_of`, only once reviewed (ADR-0021).

        Raises MultipleResultsFound if two reviewed periods of one name overlap; the seed
        (`seed_parameters`) refuses that."""
        statement = select(_parameters).where(
            _parameters.c.name == name,
            _parameters.c.reviewed_by.is_not(None),
            _parameters.c.valid_from <= as_of,
            (_parameters.c.valid_to.is_(None)) | (_parameters.c.valid_to > as_of),
        )
        row = await self._one(statement)
        return None if row is None else _parameter(row).served()

    async def reviewed_parameters(self, as_of: date) -> list[ServedParameter]:
        """Every reviewed parameter in force on `as_of`, by name (ADR-0028: the command running
        the rules loads them)."""
        statement = (
            select(_parameters)
            .where(_parameters.c.reviewed_by.is_not(None), _in_force(_parameters, as_of))
            .order_by(_parameters.c.name)
        )
        return [_parameter(row).served() for row in await self._all(statement)]

    async def reviewed_parameter_periods(self) -> list[ServedParameter]:
        """Every reviewed period of every parameter, by name and period. The rules pick for each
        month the period in force, else the latest one on or before it, carried forward as
        assumed unchanged (D15; `RuleParameters.for_month`)."""
        statement = (
            select(_parameters)
            .where(_parameters.c.reviewed_by.is_not(None))
            .order_by(_parameters.c.name, _parameters.c.valid_from)
        )
        return [_parameter(row).served() for row in await self._all(statement)]

    async def parameters_named(self, names: Collection[str]) -> list[Parameter]:
        """Every stored period of these parameters, reviewed or not, by name and period."""
        if not names:
            return []
        statement = (
            select(_parameters)
            .where(_parameters.c.name.in_(sorted(names)))
            .order_by(_parameters.c.name, _parameters.c.valid_from)
        )
        return [_parameter(row) for row in await self._all(statement)]

    async def get_event(self, id: UUID) -> CorpusEvent | None:
        row = await self._one(select(_events).where(_events.c.id == id))
        return None if row is None else CorpusEvent.model_validate(row)

    async def _best_chunks(
        self,
        order: ColumnElement[Any],
        where: list[ColumnElement[bool]],
        score: ColumnElement[Any],
        *,
        descending: bool,
        limit: int,
    ) -> list[tuple[UUID, UUID]]:
        ranked = (
            select(
                _chunks.c.section_version_id,
                _chunks.c.id.label("chunk_id"),
                score.label("score"),
                func.row_number()
                .over(partition_by=_chunks.c.section_version_id, order_by=(order, _chunks.c.id))
                .label("position"),
            )
            .join(_section_versions, _section_versions.c.id == _chunks.c.section_version_id)
            .join(_sections, _sections.c.id == _section_versions.c.section_id)
            .join(_documents, _documents.c.id == _sections.c.document_id)
            .where(*where)
            .subquery()
        )
        statement = (
            select(ranked.c.section_version_id, ranked.c.chunk_id)
            .where(ranked.c.position == 1)
            .order_by(
                ranked.c.score.desc() if descending else ranked.c.score.asc(),
                ranked.c.section_version_id,
            )
            .limit(limit)
        )
        rows = (await self._session.execute(statement)).all()
        return [(row.section_version_id, row.chunk_id) for row in rows]

    async def _insert(self, table: Table, values: dict[str, Any]) -> None:
        await self._session.execute(insert(table).values(values))

    async def _insert_many(self, table: Table, rows: list[dict[str, Any]]) -> None:
        if rows:
            await self._session.execute(insert(table), rows)

    async def _one(self, statement: Select[Any]) -> dict[str, Any] | None:
        row = (await self._session.execute(statement)).mappings().one_or_none()
        return None if row is None else dict(row)

    async def _all(self, statement: Select[Any]) -> list[dict[str, Any]]:
        return [dict(row) for row in (await self._session.execute(statement)).mappings()]
