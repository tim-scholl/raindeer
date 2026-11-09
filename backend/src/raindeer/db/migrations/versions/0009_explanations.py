"""Stored explanations of decisions (task 7.12; ADR-0024).

- `explanations`: one decision explained in one locale with one prompt version. `content` (the
  four modes as verified claims) is encrypted with the user's data key; `removed_claims` is a
  count, `failure_reason` a code. One `preparing` or `ready` explanation per decision, locale and
  prompt version (a partial unique index); a `failed` one stays next to a later request's.

Their citations are `citations` rows owned by the explanation, as before. The downgrade drops
the table; the explanations are lost, and citations that pointed to them are left behind.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "explanations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("locale", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("removed_claims", sa.Integer(), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "decision_id"],
            ["decisions.user_id", "decisions.id"],
            name=op.f("fk_explanations_user_id_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            name=op.f("fk_explanations_user_id_origin_event_id_events"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_explanations_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_explanations")),
    )
    op.create_index(
        "ix_explanations_user_id_status", "explanations", ["user_id", "status"], unique=False
    )
    op.create_index(
        "ix_explanations_user_id_decision_id",
        "explanations",
        ["user_id", "decision_id"],
        unique=False,
    )
    op.create_index(
        "uq_explanations_user_id_decision_id_locale_prompt_version",
        "explanations",
        ["user_id", "decision_id", "locale", "prompt_version"],
        unique=True,
        postgresql_where=sa.text("status IN ('preparing', 'ready')"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_explanations_user_id_decision_id_locale_prompt_version", table_name="explanations"
    )
    op.drop_index("ix_explanations_user_id_decision_id", table_name="explanations")
    op.drop_index("ix_explanations_user_id_status", table_name="explanations")
    op.drop_table("explanations")
