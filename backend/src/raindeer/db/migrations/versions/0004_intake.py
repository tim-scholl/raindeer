"""Document intake: failure reasons, file hashes per user, parse paths, decision review fields
(task 3.1; ADR-0015, ADR-0016).

- `documents.failure_reason`: plaintext reason code, set exactly when a document failed.
- `documents`: unique `(user_id, sha256)`; a repeated upload returns the existing document.
- `extractions.parse_path`: plaintext code. No backfill: no extraction exists before intake.
- `decisions.income_basis_monthly` (encrypted) and `decisions.corrected_fields` (field names).

`extractions.validation_errors` keeps its column; its encrypted content becomes a list of
field issues (field name and reason code) instead of a list of strings.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_documents_user_id_sha256"), "documents", ["user_id", "sha256"]
    )
    op.add_column("extractions", sa.Column("parse_path", sa.Text(), nullable=False))
    op.add_column("decisions", sa.Column("income_basis_monthly", sa.LargeBinary(), nullable=True))
    # The default fills existing rows only; the repository always writes the column.
    op.add_column(
        "decisions",
        sa.Column(
            "corrected_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.alter_column("decisions", "corrected_fields", server_default=None)


def downgrade() -> None:
    op.drop_column("decisions", "corrected_fields")
    op.drop_column("decisions", "income_basis_monthly")
    op.drop_column("extractions", "parse_path")
    op.drop_constraint(op.f("uq_documents_user_id_sha256"), "documents", type_="unique")
    op.drop_column("documents", "failure_reason")
