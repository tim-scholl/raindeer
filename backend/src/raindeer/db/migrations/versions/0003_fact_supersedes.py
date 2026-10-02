"""Facts point to the fact they replaced: `facts.supersedes_id` (task 1.6).

The reference includes `user_id`, so a fact can only supersede its own user's fact; that needs
the unique constraint on `(user_id, id)`.

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("facts", sa.Column("supersedes_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(op.f("uq_facts_user_id_id"), "facts", ["user_id", "id"])
    op.create_foreign_key(
        op.f("fk_facts_user_id_supersedes_id_facts"),
        "facts",
        "facts",
        ["user_id", "supersedes_id"],
        ["user_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_facts_user_id_supersedes_id_facts"), "facts", type_="foreignkey")
    op.drop_constraint(op.f("uq_facts_user_id_id"), "facts", type_="unique")
    op.drop_column("facts", "supersedes_id")
