"""Parameter sources and benefit traces (task 6.1; ADR-0021 amendment 2026-11-10, ADR-0028).

- `parameters.source_kind`: `corpus` (as before: `source_section_version_id`) or `external` (a
  committed snapshot: `source_title`, `source_url`, `source_published`, `source_read_on`,
  `source_snapshot`, a path under `evals/fixtures/reference/`). `source_section_version_id`
  becomes nullable; a check requires exactly one kind's fields. Stored rows are corpus rows.
- `benefits.trace`: the rules engine's trace, encrypted with the user's data key.

`findings.kind` has no check in the database, so the new finding kind (D20) needs no change here.

The downgrade deletes the external parameter rows, which can't cite a section version; they are
public data that `seed_parameters` writes again. Stored traces are lost.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ONE_SOURCE_KIND = (
    "(source_kind = 'corpus' AND source_section_version_id IS NOT NULL"
    " AND source_title IS NULL AND source_url IS NULL AND source_published IS NULL"
    " AND source_read_on IS NULL AND source_snapshot IS NULL)"
    " OR (source_kind = 'external' AND source_section_version_id IS NULL"
    " AND source_title IS NOT NULL AND source_url IS NOT NULL AND source_published IS NOT NULL"
    " AND source_read_on IS NOT NULL AND source_snapshot IS NOT NULL)"
)
EXTERNAL_COLUMNS = (
    ("source_title", sa.Text()),
    ("source_url", sa.Text()),
    ("source_published", sa.Date()),
    ("source_read_on", sa.Date()),
    ("source_snapshot", sa.Text()),
)


def upgrade() -> None:
    op.add_column("parameters", sa.Column("source_kind", sa.Text(), nullable=True))
    op.execute("UPDATE parameters SET source_kind = 'corpus'")
    op.alter_column("parameters", "source_kind", existing_type=sa.Text(), nullable=False)
    for name, type_ in EXTERNAL_COLUMNS:
        op.add_column("parameters", sa.Column(name, type_, nullable=True))
    op.alter_column(
        "parameters", "source_section_version_id", existing_type=sa.Uuid(), nullable=True
    )
    op.create_check_constraint(op.f("ck_parameters_one_source_kind"), "parameters", ONE_SOURCE_KIND)
    op.add_column("benefits", sa.Column("trace", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("benefits", "trace")
    op.drop_constraint(op.f("ck_parameters_one_source_kind"), "parameters", type_="check")
    op.execute("DELETE FROM parameters WHERE source_kind = 'external'")
    op.alter_column(
        "parameters", "source_section_version_id", existing_type=sa.Uuid(), nullable=False
    )
    for name, _ in reversed(EXTERNAL_COLUMNS):
        op.drop_column("parameters", name)
    op.drop_column("parameters", "source_kind")
