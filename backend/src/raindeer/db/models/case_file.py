"""The user-owned case-file tables (plan: Data model v1).

`bytes` columns are encrypted with the user's data key: the plan's † columns plus those added by
the ADR-0009 amendment of 2026-09-29. Object references to more than one table are stored as
`<name>_type` and `<name>_id` without a foreign key; periods as `<name>_start` and `<name>_end`.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from raindeer.db.models.base import Base, CaseTable, case_table_args, same_user_reference


class DocumentRow(CaseTable, Base):
    __tablename__ = "documents"
    __table_args__ = case_table_args(
        __tablename__,
        UniqueConstraint("user_id", "id"),
        # One row per file and user: a repeated upload returns the existing document (ADR-0015).
        UniqueConstraint("user_id", "sha256"),
    )

    type: Mapped[str]
    storage_key: Mapped[str | None]
    sha256: Mapped[str]
    mime: Mapped[str]
    pages: Mapped[int | None]
    received_via: Mapped[str]
    received_at: Mapped[datetime]
    # A reason code, set exactly when the document failed.
    failure_reason: Mapped[str | None]
    # When the user took the failed document off Now (task 13.1). Not part of the domain
    # `Document`: only `DocumentRepository` reads and writes it.
    attention_dismissed_at: Mapped[datetime | None]


class ExtractionRow(CaseTable, Base):
    __tablename__ = "extractions"
    __table_args__ = case_table_args(__tablename__, same_user_reference("document_id", "documents"))

    document_id: Mapped[UUID]
    schema_type: Mapped[str]
    schema_version: Mapped[str]
    payload: Mapped[bytes]
    model_alias: Mapped[str]
    prompt_version: Mapped[str]
    parse_path: Mapped[str]
    # Field names and reason codes only, encrypted all the same.
    validation_errors: Mapped[bytes]


class FactRow(CaseTable, Base):
    __tablename__ = "facts"
    __table_args__ = case_table_args(
        __tablename__,
        UniqueConstraint("user_id", "id"),
        same_user_reference("supersedes_id", "facts"),
        Index("ix_facts_user_id_key", "user_id", "key"),
    )

    key: Mapped[str]
    value: Mapped[bytes]
    valid_from: Mapped[date | None]
    valid_to: Mapped[date | None]
    source_type: Mapped[str]
    # Document, extraction or scenario; no foreign key because it can be any of them.
    source_id: Mapped[UUID | None]
    # The earlier fact this one replaced (correct_fact, a repeated answer, a confirmation).
    supersedes_id: Mapped[UUID | None]


class DecisionRow(CaseTable, Base):
    __tablename__ = "decisions"
    __table_args__ = case_table_args(
        __tablename__,
        UniqueConstraint("user_id", "id"),
        same_user_reference("document_id", "documents"),
    )

    document_id: Mapped[UUID]
    # Empty on a proposed decision when the field went to review (migration 0005).
    authority: Mapped[str | None]
    benefit: Mapped[str | None]
    decision_date: Mapped[date | None]
    sent_date: Mapped[date | None]
    delivery_method: Mapped[str | None]
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    amount: Mapped[bytes | None]
    # Statute references and the authority's appeal instructions: not the user's values.
    legal_basis: Mapped[list[Any]] = mapped_column(JSONB)
    appeal: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    income_basis_monthly: Mapped[bytes | None]
    # Names of the fields the user corrected in the review, never their values.
    corrected_fields: Mapped[list[Any]] = mapped_column(JSONB)


class BenefitRow(CaseTable, Base):
    __tablename__ = "benefits"
    __table_args__ = case_table_args(__tablename__)

    benefit_code: Mapped[str]
    amount_monthly: Mapped[bytes | None]
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    basis: Mapped[list[Any]] = mapped_column(JSONB)
    rules_version: Mapped[str]
    # The rules engine's trace (ADR-0028, migration 0011).
    trace: Mapped[bytes | None]


class DeadlineRow(CaseTable, Base):
    __tablename__ = "deadlines"
    __table_args__ = case_table_args(
        __tablename__,
        same_user_reference("source_decision_id", "decisions"),
        Index("ix_deadlines_user_id_due_date", "user_id", "due_date"),
        # One deadline per decision and kind (ADR-0018); deadlines without a decision repeat.
        Index(
            "uq_deadlines_user_id_source_decision_id_kind",
            "user_id",
            "source_decision_id",
            "kind",
            unique=True,
            postgresql_where=text("source_decision_id IS NOT NULL"),
        ),
    )

    kind: Mapped[str]
    due_date: Mapped[date]
    rule_id: Mapped[str]
    rule_inputs: Mapped[bytes]
    source_decision_id: Mapped[UUID | None]


class ObligationRow(CaseTable, Base):
    __tablename__ = "obligations"
    __table_args__ = case_table_args(__tablename__)

    kind: Mapped[str]
    recurrence: Mapped[str]
    dtstart: Mapped[date]
    next_due: Mapped[date | None]
    source_type: Mapped[str | None]
    source_id: Mapped[UUID | None]


class FindingRow(CaseTable, Base):
    __tablename__ = "findings"
    __table_args__ = case_table_args(__tablename__)

    kind: Mapped[str]
    severity: Mapped[str]
    payload: Mapped[bytes]
    title: Mapped[bytes | None]
    body: Mapped[bytes | None]
    related_objects: Mapped[list[Any]] = mapped_column(JSONB)


class ScenarioRow(CaseTable, Base):
    __tablename__ = "scenarios"
    __table_args__ = case_table_args(__tablename__)

    type: Mapped[str]
    inputs: Mapped[bytes]
    results: Mapped[bytes | None]
    rules_version: Mapped[str]


class DraftRow(CaseTable, Base):
    __tablename__ = "drafts"
    __table_args__ = case_table_args(__tablename__)

    type: Mapped[str]
    language: Mapped[str]
    fields: Mapped[bytes]
    body: Mapped[bytes | None]
    translation: Mapped[bytes | None]
    source_object_type: Mapped[str | None]
    source_object_id: Mapped[UUID | None]
    submitted_at: Mapped[datetime | None]
    reply_due: Mapped[date | None]
    # The drafter's run (task 7.14): its status, when it was asked for, why it failed, and the
    # drafted fields' verified claims (encrypted).
    text_status: Mapped[str]
    text_requested_at: Mapped[datetime | None]
    text_failure_reason: Mapped[str | None]
    drafted: Mapped[bytes | None]


class CitationRow(CaseTable, Base):
    __tablename__ = "citations"
    __table_args__ = case_table_args(
        __tablename__,
        Index("ix_citations_user_id_owner_type_owner_id", "user_id", "owner_type", "owner_id"),
    )

    owner_type: Mapped[str]
    owner_id: Mapped[UUID]
    # A citation is always one exact wording (ADR-0020).
    section_version_id: Mapped[UUID] = mapped_column(ForeignKey("section_versions.id"))
    claim: Mapped[bytes]
    verifier_alias: Mapped[str | None]


class NotificationRow(CaseTable, Base):
    __tablename__ = "notifications"
    __table_args__ = case_table_args(
        __tablename__,
        # Scheduling is idempotent (ADR-0019).
        UniqueConstraint("user_id", "object_type", "object_id", "channel", "send_at"),
        # The sending scan across users: scheduled notifications that are due.
        Index("ix_notifications_status_send_at", "status", "send_at"),
    )

    object_type: Mapped[str]
    object_id: Mapped[UUID]
    channel: Mapped[str]
    send_at: Mapped[datetime]
    lead_days: Mapped[int]
    sent_at: Mapped[datetime | None]


class ChatMessageRow(CaseTable, Base):
    __tablename__ = "chat_messages"
    __table_args__ = case_table_args(
        __tablename__,
        Index("ix_chat_messages_user_id_thread_id", "user_id", "thread_id"),
    )

    thread_id: Mapped[UUID]
    context_object_type: Mapped[str | None]
    context_object_id: Mapped[UUID | None]
    role: Mapped[str]
    content: Mapped[bytes]
    tool_calls: Mapped[bytes]
    # `chat` or `what_if`: the agent that answers the thread (ADR-0033, migration 0012).
    agent: Mapped[str]


class ExplanationRow(CaseTable, Base):
    __tablename__ = "explanations"
    __table_args__ = case_table_args(
        __tablename__,
        same_user_reference("decision_id", "decisions"),
        Index("ix_explanations_user_id_decision_id", "user_id", "decision_id"),
        # One preparing or ready explanation per decision, locale and prompt version; a failed
        # one stays next to the one asked for after it (ADR-0024).
        Index(
            "uq_explanations_user_id_decision_id_locale_prompt_version",
            "user_id",
            "decision_id",
            "locale",
            "prompt_version",
            unique=True,
            postgresql_where=text("status IN ('preparing', 'ready')"),
        ),
    )

    decision_id: Mapped[UUID]
    locale: Mapped[str]
    prompt_version: Mapped[str]
    as_of: Mapped[date]
    content: Mapped[bytes | None]
    removed_claims: Mapped[int]
    failure_reason: Mapped[str | None]
