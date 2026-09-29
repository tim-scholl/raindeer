"""The append-only event log: one row per command (ADR-0008)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from raindeer.db.models.base import Base


class EventRow(Base):
    """Append-only: a trigger in the migration rejects every UPDATE."""

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("user_id", "command", "idempotency_key"),
        # Target of the case tables' (user_id, origin_event_id) foreign keys.
        UniqueConstraint("user_id", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    command: Mapped[str]
    actor_kind: Mapped[str]
    actor_id: Mapped[str]
    idempotency_key: Mapped[UUID | None]
    # HMAC keyed from the user's data key; NULL only on the tombstone's delete_account event.
    payload_hash: Mapped[bytes | None]
    correlation_id: Mapped[UUID]
    # Object references only ({type, id, status}), never personal values.
    result: Mapped[list[Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
