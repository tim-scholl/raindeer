"""Case file: users, wrapped data keys, append-only events and the user-owned case tables.

Generated with autogenerate, then edited: the users -> events foreign key is added after both
tables exist (they reference each other), and a trigger makes `events` append-only (ADR-0008).

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


EVENTS_APPEND_ONLY_FUNCTION = """
CREATE FUNCTION raindeer_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'events are append-only (ADR-0008)';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("keycloak_sub", sa.Text(), nullable=True),
        sa.Column("locale", sa.Text(), nullable=True),
        sa.Column("plain_language", sa.Boolean(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("keycloak_sub", name=op.f("uq_users_keycloak_sub")),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("command", sa.Text(), nullable=False),
        sa.Column("actor_kind", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
        sa.Column("payload_hash", sa.LargeBinary(), nullable=True),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_events_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
        sa.UniqueConstraint(
            "user_id",
            "command",
            "idempotency_key",
            name=op.f("uq_events_user_id_command_idempotency_key"),
        ),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_events_user_id_id")),
    )
    op.create_foreign_key(
        op.f("fk_users_origin_event_id_events"),
        "users",
        "events",
        ["origin_event_id"],
        ["id"],
        ondelete="SET NULL",
        deferrable=True,
        initially="DEFERRED",
    )
    # A statement trigger, so even an UPDATE that matches no rows fails. DELETE stays allowed:
    # delete_account removes the user's events (ADR-0009).
    op.execute(EVENTS_APPEND_ONLY_FUNCTION)
    op.execute(
        "CREATE TRIGGER events_append_only BEFORE UPDATE ON events "
        "FOR EACH STATEMENT EXECUTE FUNCTION raindeer_events_append_only()"
    )
    op.create_table(
        "user_keys",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("wrapped_dek", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_user_keys_user_id_users")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_keys")),
    )
    op.create_table(
        "benefits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_code", sa.Text(), nullable=False),
        sa.Column("amount_monthly", sa.LargeBinary(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("basis", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rules_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_benefits_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_benefits_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benefits")),
    )
    op.create_index("ix_benefits_user_id_status", "benefits", ["user_id", "status"], unique=False)
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("context_object_type", sa.Text(), nullable=True),
        sa.Column("context_object_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("tool_calls", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_chat_messages_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_chat_messages_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(
        "ix_chat_messages_user_id_status", "chat_messages", ["user_id", "status"], unique=False
    )
    op.create_index(
        "ix_chat_messages_user_id_thread_id",
        "chat_messages",
        ["user_id", "thread_id"],
        unique=False,
    )
    op.create_table(
        "citations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("owner_type", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("section_version_id", sa.Uuid(), nullable=False),
        sa.Column("claim", sa.LargeBinary(), nullable=False),
        sa.Column("verifier_alias", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_citations_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_citations_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_citations")),
    )
    op.create_index(
        "ix_citations_user_id_owner_type_owner_id",
        "citations",
        ["user_id", "owner_type", "owner_id"],
        unique=False,
    )
    op.create_index("ix_citations_user_id_status", "citations", ["user_id", "status"], unique=False)
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("mime", sa.Text(), nullable=False),
        sa.Column("pages", sa.Integer(), nullable=True),
        sa.Column("received_via", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_documents_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_documents_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_documents_user_id_id")),
    )
    op.create_index("ix_documents_user_id_status", "documents", ["user_id", "status"], unique=False)
    op.create_table(
        "drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("fields", sa.LargeBinary(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("translation", sa.LargeBinary(), nullable=True),
        sa.Column("source_object_type", sa.Text(), nullable=True),
        sa.Column("source_object_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reply_due", sa.Date(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_drafts_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_drafts_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drafts")),
    )
    op.create_index("ix_drafts_user_id_status", "drafts", ["user_id", "status"], unique=False)
    op.create_table(
        "facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.LargeBinary(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_facts_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_facts_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_facts")),
    )
    op.create_index("ix_facts_user_id_key", "facts", ["user_id", "key"], unique=False)
    op.create_index("ix_facts_user_id_status", "facts", ["user_id", "status"], unique=False)
    op.create_table(
        "findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.Column("title", sa.LargeBinary(), nullable=True),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("related_objects", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_findings_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_findings_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_findings")),
    )
    op.create_index("ix_findings_user_id_status", "findings", ["user_id", "status"], unique=False)
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("object_type", sa.Text(), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("send_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_notifications_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_notifications_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        "ix_notifications_user_id_status", "notifications", ["user_id", "status"], unique=False
    )
    op.create_table(
        "obligations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("recurrence", sa.Text(), nullable=False),
        sa.Column("next_due", sa.Date(), nullable=True),
        sa.Column("source_type", sa.Text(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_obligations_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_obligations_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_obligations")),
    )
    op.create_index(
        "ix_obligations_user_id_status", "obligations", ["user_id", "status"], unique=False
    )
    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("inputs", sa.LargeBinary(), nullable=False),
        sa.Column("results", sa.LargeBinary(), nullable=True),
        sa.Column("rules_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_scenarios_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_scenarios_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scenarios")),
    )
    op.create_index("ix_scenarios_user_id_status", "scenarios", ["user_id", "status"], unique=False)
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("authority", sa.Text(), nullable=False),
        sa.Column("benefit", sa.Text(), nullable=False),
        sa.Column("decision_date", sa.Date(), nullable=False),
        sa.Column("sent_date", sa.Date(), nullable=True),
        sa.Column("delivery_method", sa.Text(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("amount", sa.LargeBinary(), nullable=True),
        sa.Column("legal_basis", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("appeal", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "document_id"],
            ["documents.user_id", "documents.id"],
            name=op.f("fk_decisions_user_id_document_id_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_decisions_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_decisions_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_decisions_user_id_id")),
    )
    op.create_index("ix_decisions_user_id_status", "decisions", ["user_id", "status"], unique=False)
    op.create_table(
        "extractions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("schema_type", sa.Text(), nullable=False),
        sa.Column("schema_version", sa.Text(), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.Column("model_alias", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("validation_errors", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "document_id"],
            ["documents.user_id", "documents.id"],
            name=op.f("fk_extractions_user_id_document_id_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_extractions_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_extractions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extractions")),
    )
    op.create_index(
        "ix_extractions_user_id_status", "extractions", ["user_id", "status"], unique=False
    )
    op.create_table(
        "deadlines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("rule_inputs", sa.LargeBinary(), nullable=False),
        sa.Column("source_decision_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_deadlines_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "source_decision_id"],
            ["decisions.user_id", "decisions.id"],
            name=op.f("fk_deadlines_user_id_source_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_deadlines_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deadlines")),
    )
    op.create_index(
        "ix_deadlines_user_id_due_date", "deadlines", ["user_id", "due_date"], unique=False
    )
    op.create_index("ix_deadlines_user_id_status", "deadlines", ["user_id", "status"], unique=False)


def downgrade() -> None:
    op.drop_constraint(op.f("fk_users_origin_event_id_events"), "users", type_="foreignkey")
    op.drop_index("ix_deadlines_user_id_status", table_name="deadlines")
    op.drop_index("ix_deadlines_user_id_due_date", table_name="deadlines")
    op.drop_table("deadlines")
    op.drop_index("ix_extractions_user_id_status", table_name="extractions")
    op.drop_table("extractions")
    op.drop_index("ix_decisions_user_id_status", table_name="decisions")
    op.drop_table("decisions")
    op.drop_index("ix_scenarios_user_id_status", table_name="scenarios")
    op.drop_table("scenarios")
    op.drop_index("ix_obligations_user_id_status", table_name="obligations")
    op.drop_table("obligations")
    op.drop_index("ix_notifications_user_id_status", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_findings_user_id_status", table_name="findings")
    op.drop_table("findings")
    op.drop_index("ix_facts_user_id_status", table_name="facts")
    op.drop_index("ix_facts_user_id_key", table_name="facts")
    op.drop_table("facts")
    op.drop_index("ix_drafts_user_id_status", table_name="drafts")
    op.drop_table("drafts")
    op.drop_index("ix_documents_user_id_status", table_name="documents")
    op.drop_table("documents")
    op.drop_index("ix_citations_user_id_status", table_name="citations")
    op.drop_index("ix_citations_user_id_owner_type_owner_id", table_name="citations")
    op.drop_table("citations")
    op.drop_index("ix_chat_messages_user_id_thread_id", table_name="chat_messages")
    op.drop_index("ix_chat_messages_user_id_status", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_benefits_user_id_status", table_name="benefits")
    op.drop_table("benefits")
    op.drop_table("user_keys")
    op.drop_table("events")
    op.execute("DROP FUNCTION raindeer_events_append_only()")
    op.drop_table("users")
