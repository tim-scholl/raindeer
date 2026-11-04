"""The letter language of a draft (task 7.10; ADR-0025, ADR-0008 amendment 2026-11-04).

- `drafts.language`: `fi` or `sv`, the language the body is rendered in. Not encrypted, like
  `users.locale`. Drafts written before this revision become Finnish letters.

The downgrade drops the column; the languages are lost.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("language", sa.Text(), nullable=True))
    op.execute("UPDATE drafts SET language = 'fi'")
    op.alter_column("drafts", "language", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    op.drop_column("drafts", "language")
