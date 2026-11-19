"""Users and their wrapped data keys (ADR-0009, ADR-0010)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from raindeer.db.models.base import Base


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # keycloak_sub and the preferences are NULL on a deleted user's tombstone.
    keycloak_sub: Mapped[str | None] = mapped_column(unique=True)
    locale: Mapped[str | None]
    plain_language: Mapped[bool | None]
    email_reminders: Mapped[bool | None]
    status: Mapped[str]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    # use_alter: users and events reference each other. SET NULL: delete_account removes the
    # register_user event but keeps the tombstone. Indexed: each deleted event's SET NULL would
    # otherwise scan `users`.
    origin_event_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "events.id",
            ondelete="SET NULL",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        index=True,
    )


class UserKeyRow(Base):
    __tablename__ = "user_keys"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    # Already encrypted, under the master key (EnvKeyProvider), not the user's own key.
    wrapped_dek: Mapped[bytes]
    key_version: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
