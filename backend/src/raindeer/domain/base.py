"""Base classes for domain models: frozen, strict about extra fields, timezone-aware."""

from typing import Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator


class DomainModel(BaseModel):
    """Immutable value or object.

    Change objects with `evolve`, never `model_copy(update=...)`: Pydantic skips validation
    there, so invariants would silently not hold. `dict` fields (JSON payloads) are not frozen
    by Pydantic; treat them as read-only too.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    def evolve(self, **changes: Any) -> Self:
        """A validated copy with `changes` applied."""
        return self.model_validate({**self.__dict__, **changes})


class Timestamped(DomainModel):
    """Fields every stored object has, except events."""

    id: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def _updated_not_before_created(self) -> Self:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at is before created_at")
        return self


class CaseObject(Timestamped):
    """An object in one user's case file. Subclasses declare `status` with their own enum."""

    user_id: UUID
    # The event whose command created this object (ADR-0008).
    origin_event_id: UUID
