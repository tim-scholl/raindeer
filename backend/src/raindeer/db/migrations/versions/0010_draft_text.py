"""The drafter's run on a draft (task 7.14; ADR-0025 amendment 2026-11-02).

- `drafts.text_status`: `none`, `preparing`, `ready` or `failed`; drafts written before this
  revision were never drafted (`none`).
- `drafts.text_requested_at`: when the drafter was last asked for.
- `drafts.text_failure_reason`: a code, set when the text failed.
- `drafts.drafted`: the drafted fields' verified claims, encrypted with the user's data key.

Their citations are `citations` rows owned by the draft. The downgrade drops the columns; the
drafted claims are lost (the field texts stay), and citations that pointed to them are left.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("text_status", sa.Text(), nullable=True))
    op.add_column(
        "drafts", sa.Column("text_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("drafts", sa.Column("text_failure_reason", sa.Text(), nullable=True))
    op.add_column("drafts", sa.Column("drafted", sa.LargeBinary(), nullable=True))
    op.execute("UPDATE drafts SET text_status = 'none'")
    op.alter_column("drafts", "text_status", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    op.drop_column("drafts", "drafted")
    op.drop_column("drafts", "text_failure_reason")
    op.drop_column("drafts", "text_requested_at")
    op.drop_column("drafts", "text_status")
