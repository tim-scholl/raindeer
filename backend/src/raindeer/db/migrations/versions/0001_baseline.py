"""Baseline: empty app schema plus Procrastinate's job queue schema.

The Procrastinate schema is a frozen copy of 3.10.0's `procrastinate/sql/schema.sql`, so a
fresh database always ends up at 3.10.0 here, whatever version is installed. To upgrade
Procrastinate, add a revision that runs the new version's files from
`procrastinate/sql/migrations` in order, then raise the bound in pyproject.toml.

Revision ID: 0001
Revises:
Create Date: 2026-09-29
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROCRASTINATE_SCHEMA = Path(__file__).parent.parent / "sql" / "procrastinate-3.10.0-schema.sql"


def upgrade() -> None:
    # Driver-level execution skips SQLAlchemy's bind-parameter parsing. psycopg still gets an
    # (empty) parameter set and treats % as a placeholder, so escape it the way
    # procrastinate's SchemaManager.apply_schema does.
    schema_sql = PROCRASTINATE_SCHEMA.read_text(encoding="utf-8").replace("%", "%%")
    op.get_bind().exec_driver_sql(schema_sql)


def downgrade() -> None:
    raise NotImplementedError(
        "The baseline can't be downgraded; recreate the database instead "
        "(Procrastinate ships no drop script)."
    )
