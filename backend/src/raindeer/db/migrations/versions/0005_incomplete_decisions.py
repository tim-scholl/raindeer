"""Incomplete proposed decisions: `authority`, `benefit` and `decision_date` become nullable
(task 3.12; owner decision 2026-10-09, ADR-0016 amendment).

A field that failed validation stays empty on the proposed decision until the review supplies
it; the domain requires all three once a decision is active or superseded.

The downgrade restores `NOT NULL` and fails while any decision lacks one of the three values:
those rows can't be represented before this revision, and deleting them would lose user data.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("decisions", "authority", existing_type=sa.Text(), nullable=True)
    op.alter_column("decisions", "benefit", existing_type=sa.Text(), nullable=True)
    op.alter_column("decisions", "decision_date", existing_type=sa.Date(), nullable=True)


def downgrade() -> None:
    op.alter_column("decisions", "decision_date", existing_type=sa.Date(), nullable=False)
    op.alter_column("decisions", "benefit", existing_type=sa.Text(), nullable=False)
    op.alter_column("decisions", "authority", existing_type=sa.Text(), nullable=False)
