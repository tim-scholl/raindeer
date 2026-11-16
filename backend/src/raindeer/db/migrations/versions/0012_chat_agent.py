"""The agent that answers a chat thread (task 11.3; ADR-0033).

- `chat_messages.agent`: `chat` or `what_if`, plain text like the other kinds (the domain model
  checks it). Messages written before this revision are chat messages (`chat`).

The downgrade deletes the What if threads' messages and the citations they own: without the
column they would read as chat messages, and their answers, which hold simulations and estimates,
don't parse in the earlier code. Then it drops the column.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("agent", sa.Text(), nullable=True))
    op.execute("UPDATE chat_messages SET agent = 'chat'")
    op.alter_column("chat_messages", "agent", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    op.execute(
        "DELETE FROM citations WHERE owner_type = 'chat_message' AND owner_id IN"
        " (SELECT id FROM chat_messages WHERE agent = 'what_if')"
    )
    op.execute("DELETE FROM chat_messages WHERE agent = 'what_if'")
    op.drop_column("chat_messages", "agent")
