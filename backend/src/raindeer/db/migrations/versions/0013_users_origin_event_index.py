"""An index on `users.origin_event_id` (task 9.5).

`delete_account` deletes the user's events, and each one's `ON DELETE SET NULL` on
`users.origin_event_id` scanned `users` without an index (task 1.10 review).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-18
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_users_origin_event_id", "users", ["origin_event_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_users_origin_event_id", table_name="users")
