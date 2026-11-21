"""`documents.attention_dismissed_at` (task 13.1): when the user took a failed document off Now.

A nullable timestamp, plaintext like every timestamp (ADR-0009). Read only by the documents
list; `retry_document` clears it.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("attention_dismissed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("documents", "attention_dismissed_at")
