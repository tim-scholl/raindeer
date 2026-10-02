"""Declarative base, constraint names, and the columns every case-file table shares.

Tables only hold bytes in encrypted columns; repositories encrypt and decrypt (ADR-0009).
"""

from datetime import date, datetime
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import UUID

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    Text,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import SchemaItem

if TYPE_CHECKING:
    # Types only: the API imports these models and shouldn't load Alembic.
    from alembic.runtime.environment import NameFilterParentNames, NameFilterType

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        str: Text(),
        bytes: LargeBinary(),
        UUID: Uuid(),
        datetime: DateTime(timezone=True),
        date: Date(),
    }


class CaseTable:
    """Columns of every user-owned table (plan: Data model v1). Statuses are plain text: the
    domain models validate every loaded row, and kinds will grow without migrations."""

    # sort_order: ids first, then the table's own columns, then the shared bookkeeping.
    id: Mapped[UUID] = mapped_column(primary_key=True, sort_order=-2)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), sort_order=-1)
    status: Mapped[str] = mapped_column(sort_order=1)
    created_at: Mapped[datetime] = mapped_column(sort_order=2)
    updated_at: Mapped[datetime] = mapped_column(sort_order=2)
    origin_event_id: Mapped[UUID] = mapped_column(sort_order=2)


def case_table_args(table: str, *extra: SchemaItem) -> tuple[SchemaItem, ...]:
    """Table arguments every case table shares, plus `extra`."""
    return (
        # Deferred: a command inserts its objects first and its event last (ADR-0008). Including
        # user_id means an object can only point at its own user's event.
        ForeignKeyConstraint(
            ["user_id", "origin_event_id"],
            ["events.user_id", "events.id"],
            deferrable=True,
            initially="DEFERRED",
        ),
        Index(f"ix_{table}_user_id_status", "user_id", "status"),
        *extra,
    )


def same_user_reference(column: str, target: str) -> ForeignKeyConstraint:
    """A reference to another case object that must belong to the same user."""
    return ForeignKeyConstraint(["user_id", column], [f"{target}.user_id", f"{target}.id"])


def include_in_migrations(
    name: str | None, type_: "NameFilterType", parent_names: "NameFilterParentNames"
) -> bool:
    """Autogenerate compares only the tables defined here; the baseline owns Procrastinate's."""
    if type_ == "table":
        return name in Base.metadata.tables
    return True
