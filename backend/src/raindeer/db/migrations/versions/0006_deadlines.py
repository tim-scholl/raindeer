"""Deadlines, obligations and reminders (task 4.1; ADR-0018, ADR-0019).

- `deadlines`: partial unique index `(user_id, source_decision_id, kind)` where the decision is
  set; the review proposes one deadline per decision and kind.
- `notifications.lead_days`, unique `(user_id, object_type, object_id, channel, send_at)` for
  idempotent scheduling, and an index `(status, send_at)` for the sending scan.
- `obligations.dtstart`: the first due date, from which occurrences are counted.
- `users.email_reminders`: a preference, NULL on a tombstone like the others.

Nothing created obligations or notifications before this revision; the backfills only cover
rows written by hand. The downgrade drops the new columns and indexes; their values are lost.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_deadlines_user_id_source_decision_id_kind",
        "deadlines",
        ["user_id", "source_decision_id", "kind"],
        unique=True,
        postgresql_where=sa.text("source_decision_id IS NOT NULL"),
    )

    op.add_column("notifications", sa.Column("lead_days", sa.Integer(), nullable=True))
    op.execute("UPDATE notifications SET lead_days = 0")
    op.alter_column("notifications", "lead_days", existing_type=sa.Integer(), nullable=False)
    op.create_unique_constraint(
        op.f("uq_notifications_user_id_object_type_object_id_channel_send_at"),
        "notifications",
        ["user_id", "object_type", "object_id", "channel", "send_at"],
    )
    op.create_index("ix_notifications_status_send_at", "notifications", ["status", "send_at"])

    op.add_column("obligations", sa.Column("dtstart", sa.Date(), nullable=True))
    op.execute(
        "UPDATE obligations SET dtstart = coalesce(next_due, (created_at AT TIME ZONE"
        " 'Europe/Helsinki')::date)"
    )
    op.alter_column("obligations", "dtstart", existing_type=sa.Date(), nullable=False)

    op.add_column("users", sa.Column("email_reminders", sa.Boolean(), nullable=True))
    # Default on (ADR-0019); a tombstone keeps no preferences.
    op.execute("UPDATE users SET email_reminders = true WHERE status <> 'deleted'")


def downgrade() -> None:
    op.drop_column("users", "email_reminders")
    op.drop_column("obligations", "dtstart")
    op.drop_index("ix_notifications_status_send_at", table_name="notifications")
    op.drop_constraint(
        op.f("uq_notifications_user_id_object_type_object_id_channel_send_at"),
        "notifications",
        type_="unique",
    )
    op.drop_column("notifications", "lead_days")
    op.drop_index("uq_deadlines_user_id_source_decision_id_kind", table_name="deadlines")
