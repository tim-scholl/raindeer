"""Legal corpus (task 5.1; ADR-0020, ADR-0021).

- `legal_documents`, `legal_versions` (one per fetched consolidated version and language),
  `legal_sections` (a section's identity), `section_versions` (one wording, with its own
  half-open validity), `section_version_sources`, `section_refs`, `chunks` (generated `tsv` in
  the chunk's language, `vector(1024)`, GIN and HNSW cosine indexes), `parameters`.
- `corpus_events`: the corpus commands' audit log; a trigger refuses UPDATE, DELETE and TRUNCATE.
- `citations.section_version_id` gets its foreign key. The corpus starts empty, so a stored
  citation would point nowhere: the upgrade stops with a message instead of deleting it.

`CREATE EXTENSION IF NOT EXISTS vector`: the dev databases have it from
infra/compose/postgres/init.sh (owned by the superuser), CI's superuser creates it here. The
downgrade keeps it, since the app role may not own it.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-26
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VALID_PERIOD = "valid_to IS NULL OR valid_from < valid_to"

TSV_EXPRESSION = (
    "to_tsvector(CASE language WHEN 'fin' THEN 'finnish'::regconfig"
    " WHEN 'swe' THEN 'swedish'::regconfig ELSE 'simple'::regconfig END, text)"
)

CORPUS_EVENTS_APPEND_ONLY_FUNCTION = """
CREATE FUNCTION raindeer_corpus_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'corpus_events are append-only (ADR-0020)';
END;
$$
"""


def _timestamps() -> list[sa.Column[datetime]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _refuse_orphan_citations() -> None:
    orphans: int = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM citations c WHERE NOT EXISTS"
                " (SELECT 1 FROM section_versions s WHERE s.id = c.section_version_id)"
            )
        )
        .scalar_one()
    )
    if orphans:
        raise RuntimeError(
            f"{orphans} citation row(s) point at no section version; migration 0007 adds the"
            " foreign key citations.section_version_id -> section_versions.id and deletes"
            " nothing. Resolve those rows by hand, then migrate again."
        )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "legal_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("statute_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("title_fin", sa.Text(), nullable=False),
        sa.Column("title_swe", sa.Text(), nullable=False),
        sa.Column("benefit_tags", postgresql.ARRAY(sa.Text()), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legal_documents")),
        sa.UniqueConstraint("statute_id", name=op.f("uq_legal_documents_statute_id")),
    )
    op.create_table(
        "legal_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("version_number", sa.Text(), nullable=False),
        sa.Column("date_consolidated", sa.Date(), nullable=True),
        sa.Column("source_hash", sa.Text(), nullable=False),
        sa.Column("snapshot_key", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["legal_documents.id"],
            name=op.f("fk_legal_versions_document_id_legal_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legal_versions")),
        sa.UniqueConstraint("source_hash", name=op.f("uq_legal_versions_source_hash")),
    )
    op.create_index(
        "ix_legal_versions_document_id_language_version_number",
        "legal_versions",
        ["document_id", "language", "version_number"],
    )
    op.create_table(
        "legal_sections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("section_key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["legal_documents.id"],
            name=op.f("fk_legal_sections_document_id_legal_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legal_sections")),
        sa.UniqueConstraint(
            "document_id", "section_key", name=op.f("uq_legal_sections_document_id_section_key")
        ),
    )
    op.create_table(
        "section_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("original_version", sa.Text(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=True),
        sa.Column("chapter_heading", sa.Text(), nullable=True),
        sa.Column("subsections", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("validity_uncertain", sa.Boolean(), nullable=False),
        sa.Column("temporary", sa.Boolean(), nullable=False),
        sa.Column("repealed", sa.Boolean(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(VALID_PERIOD, name=op.f("ck_section_versions_valid_period")),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["legal_sections.id"],
            name=op.f("fk_section_versions_section_id_legal_sections"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_section_versions")),
        sa.UniqueConstraint(
            "section_id",
            "language",
            "original_version",
            "content_hash",
            name=op.f("uq_section_versions_section_id_language_original_version_content_hash"),
        ),
    )
    op.create_index(
        "ix_section_versions_section_id_language_valid_from",
        "section_versions",
        ["section_id", "language", "valid_from"],
    )
    op.create_table(
        "section_version_sources",
        sa.Column("section_version_id", sa.Uuid(), nullable=False),
        sa.Column("legal_version_id", sa.Uuid(), nullable=False),
        sa.Column("eid", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["legal_version_id"],
            ["legal_versions.id"],
            name=op.f("fk_section_version_sources_legal_version_id_legal_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["section_version_id"],
            ["section_versions.id"],
            name=op.f("fk_section_version_sources_section_version_id_section_versions"),
        ),
        sa.PrimaryKeyConstraint(
            "section_version_id", "legal_version_id", name=op.f("pk_section_version_sources")
        ),
    )
    op.create_table(
        "section_refs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("from_section_version_id", sa.Uuid(), nullable=False),
        sa.Column("target_statute_id", sa.Text(), nullable=False),
        sa.Column("target_section_key", sa.Text(), nullable=True),
        sa.Column("target_subsection", sa.Integer(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("in_corpus", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["from_section_version_id"],
            ["section_versions.id"],
            name=op.f("fk_section_refs_from_section_version_id_section_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_section_refs")),
    )
    op.create_index(
        "ix_section_refs_from_section_version_id", "section_refs", ["from_section_version_id"]
    )
    op.create_index(
        "ix_section_refs_target_statute_id_target_section_key",
        "section_refs",
        ["target_statute_id", "target_section_key"],
    )
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("section_version_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(TSV_EXPRESSION, persisted=True),
            nullable=False,
        ),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("chunk_format", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(dim=1024), nullable=True),
        sa.Column("embed_model", sa.Text(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["section_version_id"],
            ["section_versions.id"],
            name=op.f("fk_chunks_section_version_id_section_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chunks")),
        sa.UniqueConstraint(
            "section_version_id",
            "chunk_format",
            "ordinal",
            name=op.f("uq_chunks_section_version_id_chunk_format_ordinal"),
        ),
    )
    op.create_index("ix_chunks_tsv", "chunks", ["tsv"], postgresql_using="gin")
    op.create_index(
        "ix_chunks_embedding",
        "chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "parameters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("value", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("source_section_version_id", sa.Uuid(), nullable=False),
        sa.Column("source_quote", sa.Text(), nullable=False),
        sa.Column("reviewed_by", sa.Text(), nullable=True),
        sa.Column("reviewed_on", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(VALID_PERIOD, name=op.f("ck_parameters_valid_period")),
        sa.ForeignKeyConstraint(
            ["source_section_version_id"],
            ["section_versions.id"],
            name=op.f("fk_parameters_source_section_version_id_section_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parameters")),
        sa.UniqueConstraint("name", "valid_from", name=op.f("uq_parameters_name_valid_from")),
    )
    op.create_table(
        "corpus_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("command", sa.Text(), nullable=False),
        sa.Column("actor_kind", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_corpus_events")),
    )
    # Statement triggers, so even a statement that matches no rows fails. Unlike `events`,
    # nothing deletes corpus events: they belong to no user.
    op.execute(CORPUS_EVENTS_APPEND_ONLY_FUNCTION)
    op.execute(
        "CREATE TRIGGER corpus_events_append_only BEFORE UPDATE OR DELETE OR TRUNCATE"
        " ON corpus_events FOR EACH STATEMENT"
        " EXECUTE FUNCTION raindeer_corpus_events_append_only()"
    )

    _refuse_orphan_citations()
    op.create_foreign_key(
        op.f("fk_citations_section_version_id_section_versions"),
        "citations",
        "section_versions",
        ["section_version_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_citations_section_version_id_section_versions"), "citations", type_="foreignkey"
    )
    op.drop_table("corpus_events")
    op.execute("DROP FUNCTION raindeer_corpus_events_append_only()")
    op.drop_table("parameters")
    op.drop_index("ix_chunks_embedding", table_name="chunks")
    op.drop_index("ix_chunks_tsv", table_name="chunks")
    op.drop_table("chunks")
    op.drop_index("ix_section_refs_target_statute_id_target_section_key", table_name="section_refs")
    op.drop_index("ix_section_refs_from_section_version_id", table_name="section_refs")
    op.drop_table("section_refs")
    op.drop_table("section_version_sources")
    op.drop_index(
        "ix_section_versions_section_id_language_valid_from", table_name="section_versions"
    )
    op.drop_table("section_versions")
    op.drop_table("legal_sections")
    op.drop_index(
        "ix_legal_versions_document_id_language_version_number", table_name="legal_versions"
    )
    op.drop_table("legal_versions")
    op.drop_table("legal_documents")
