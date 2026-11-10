"""The legal corpus tables (ADR-0020, ADR-0021): public data, owned by no user, written only by
the corpus commands. Section versions are never deleted; citations point into them."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    Numeric,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from raindeer.db.models.base import Base
from raindeer.domain.corpus import EMBEDDING_DIMENSIONS

# Half-open validity, `[valid_from, valid_to)`; never empty.
_VALID_PERIOD = "valid_to IS NULL OR valid_from < valid_to"

# The text search configuration follows the chunk's language (ADR-0021).
TSV_EXPRESSION = (
    "to_tsvector(CASE language WHEN 'fin' THEN 'finnish'::regconfig"
    " WHEN 'swe' THEN 'swedish'::regconfig ELSE 'simple'::regconfig END, text)"
)


class CorpusTable:
    # sort_order: the id first, timestamps last.
    id: Mapped[UUID] = mapped_column(primary_key=True, sort_order=-2)
    created_at: Mapped[datetime] = mapped_column(sort_order=2)
    updated_at: Mapped[datetime] = mapped_column(sort_order=2)


class LegalDocumentRow(CorpusTable, Base):
    __tablename__ = "legal_documents"
    __table_args__ = (UniqueConstraint("statute_id"),)

    statute_id: Mapped[str]
    type: Mapped[str]
    title_fin: Mapped[str]
    title_swe: Mapped[str]
    benefit_tags: Mapped[list[str]] = mapped_column(ARRAY(Text))


class LegalVersionRow(CorpusTable, Base):
    __tablename__ = "legal_versions"
    __table_args__ = (
        # A version whose XML is already stored is skipped by the sync (ADR-0020).
        UniqueConstraint("source_hash"),
        Index(
            "ix_legal_versions_document_id_language_version_number",
            "document_id",
            "language",
            "version_number",
        ),
    )

    document_id: Mapped[UUID] = mapped_column(ForeignKey("legal_documents.id"))
    language: Mapped[str]
    version_number: Mapped[str]
    date_consolidated: Mapped[date | None]
    source_hash: Mapped[str]
    snapshot_key: Mapped[str]
    fetched_at: Mapped[datetime]


class LegalSectionRow(CorpusTable, Base):
    __tablename__ = "legal_sections"
    __table_args__ = (UniqueConstraint("document_id", "section_key"),)

    document_id: Mapped[UUID] = mapped_column(ForeignKey("legal_documents.id"))
    section_key: Mapped[str]
    label: Mapped[str]


class SectionVersionRow(CorpusTable, Base):
    __tablename__ = "section_versions"
    __table_args__ = (
        # One row per distinct wording (ADR-0020); a text correction has a new hash.
        UniqueConstraint("section_id", "language", "original_version", "content_hash"),
        Index(
            "ix_section_versions_section_id_language_valid_from",
            "section_id",
            "language",
            "valid_from",
        ),
        CheckConstraint(_VALID_PERIOD, name="valid_period"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("legal_sections.id"))
    language: Mapped[str]
    original_version: Mapped[str]
    heading: Mapped[str | None]
    chapter_heading: Mapped[str | None]
    subsections: Mapped[list[Any]] = mapped_column(JSONB)
    content_hash: Mapped[str]
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]
    validity_uncertain: Mapped[bool]
    temporary: Mapped[bool]
    repealed: Mapped[bool]
    superseded_at: Mapped[datetime | None]


class SectionVersionSourceRow(Base):
    __tablename__ = "section_version_sources"
    __table_args__ = (PrimaryKeyConstraint("section_version_id", "legal_version_id"),)

    section_version_id: Mapped[UUID] = mapped_column(ForeignKey("section_versions.id"))
    legal_version_id: Mapped[UUID] = mapped_column(ForeignKey("legal_versions.id"))
    eid: Mapped[str]


class SectionRefRow(CorpusTable, Base):
    __tablename__ = "section_refs"
    __table_args__ = (
        Index("ix_section_refs_from_section_version_id", "from_section_version_id"),
        # `expand` follows references backwards too (ADR-0021).
        Index(
            "ix_section_refs_target_statute_id_target_section_key",
            "target_statute_id",
            "target_section_key",
        ),
    )

    from_section_version_id: Mapped[UUID] = mapped_column(ForeignKey("section_versions.id"))
    target_statute_id: Mapped[str]
    target_section_key: Mapped[str | None]
    target_subsection: Mapped[int | None]
    kind: Mapped[str]
    in_corpus: Mapped[bool]


class ChunkRow(CorpusTable, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("section_version_id", "chunk_format", "ordinal"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    section_version_id: Mapped[UUID] = mapped_column(ForeignKey("section_versions.id"))
    ordinal: Mapped[int]
    language: Mapped[str]
    text: Mapped[str]
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(TSV_EXPRESSION, persisted=True))
    content_hash: Mapped[str]
    chunk_format: Mapped[str]
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(EMBEDDING_DIMENSIONS))
    embed_model: Mapped[str | None]


# A parameter cites a corpus section version or an external snapshot, exactly one of the two
# (ADR-0021 amendment 2026-11-10, migration 0011).
_ONE_SOURCE_KIND = (
    "(source_kind = 'corpus' AND source_section_version_id IS NOT NULL"
    " AND source_title IS NULL AND source_url IS NULL AND source_published IS NULL"
    " AND source_read_on IS NULL AND source_snapshot IS NULL)"
    " OR (source_kind = 'external' AND source_section_version_id IS NULL"
    " AND source_title IS NOT NULL AND source_url IS NOT NULL AND source_published IS NOT NULL"
    " AND source_read_on IS NOT NULL AND source_snapshot IS NOT NULL)"
)


class ParameterRow(CorpusTable, Base):
    __tablename__ = "parameters"
    __table_args__ = (
        UniqueConstraint("name", "valid_from"),
        CheckConstraint(_VALID_PERIOD, name="valid_period"),
        CheckConstraint(_ONE_SOURCE_KIND, name="one_source_kind"),
    )

    name: Mapped[str]
    value: Mapped[Decimal] = mapped_column(Numeric)
    unit: Mapped[str]
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]
    source_kind: Mapped[str]
    source_section_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("section_versions.id")
    )
    source_title: Mapped[str | None]
    source_url: Mapped[str | None]
    source_published: Mapped[date | None]
    source_read_on: Mapped[date | None]
    # A path under evals/fixtures/reference/.
    source_snapshot: Mapped[str | None]
    source_quote: Mapped[str]
    reviewed_by: Mapped[str | None]
    reviewed_on: Mapped[date | None]
    notes: Mapped[str | None]


class CorpusEventRow(Base):
    """Append-only: a trigger in the migration rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "corpus_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    command: Mapped[str]
    actor_kind: Mapped[str]
    actor_id: Mapped[str]
    # Plain SHA-256 hex of the input: corpus input is public (ADR-0020).
    input_hash: Mapped[str]
    # Counts only.
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    correlation_id: Mapped[UUID]
    created_at: Mapped[datetime]
