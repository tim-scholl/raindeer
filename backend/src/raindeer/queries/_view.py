"""What every read model shares: the per-request context, provenance-tagged values, due dates
with days remaining, and the user commands an object offers in its current status."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._framework import HELSINKI, CommandServices
from raindeer.db.repositories import CaseRepository, UserKeyRepository
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.lifecycles import (
    DEADLINE_LIFECYCLE,
    DOCUMENT_LIFECYCLE,
    DRAFT_LIFECYCLE,
    FACT_LIFECYCLE,
    FINDING_LIFECYCLE,
)
from raindeer.domain.statuses import (
    DeadlineStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.security.crypto import FieldCipher, FileCipher
from raindeer.security.keys import DataKey, KeyProvider


class ViewNotFoundError(LookupError):
    """No such object for this user; another user's object looks exactly the same."""


class ViewModel(BaseModel):
    """A response model. Typed all the way down: no `dict[str, Any]` or bare JSON values."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Sourced[T](ViewModel):
    """A value shown to the user, with where it comes from (the provenance badge)."""

    value: T
    provenance: ProvenanceKind


class DueDate(ViewModel):
    """A date something is due, with whole days from today in Helsinki; negative once past."""

    value: date
    provenance: ProvenanceKind
    days_remaining: int


class UserAction(StrEnum):
    """User commands a view offers on an object; each is a routable command (tested)."""

    CONFIRM_FACT = "confirm_fact"
    CORRECT_FACT = "correct_fact"
    DISMISS_FACT = "dismiss_fact"
    TRACK_DEADLINE = "track_deadline"
    DISMISS_DEADLINE = "dismiss_deadline"
    COMPLETE_DEADLINE = "complete_deadline"
    ACCEPT_FINDING = "accept_finding"
    DISMISS_FINDING = "dismiss_finding"
    UPDATE_DRAFT_FIELDS = "update_draft_fields"
    ADVANCE_DRAFT_STATUS = "advance_draft_status"
    DISCARD_DRAFT = "discard_draft"
    RETRY_DOCUMENT = "retry_document"


@dataclass(frozen=True, slots=True)
class ViewContext:
    """One request's reads, bound to one user's key, the request's time and today's Helsinki
    date."""

    session: AsyncSession
    cipher: FieldCipher
    # Stored document files (ADR-0015); the bytes come from the document store.
    files: FileCipher
    now: datetime
    today: date

    def repo[R: CaseRepository[Any]](self, repository: type[R]) -> R:
        return repository(self.session, self.cipher)

    def due(self, day: date, provenance: ProvenanceKind) -> DueDate:
        return DueDate(value=day, provenance=provenance, days_remaining=(day - self.today).days)


@asynccontextmanager
async def open_view(services: CommandServices, user_id: UUID) -> AsyncIterator[ViewContext]:
    """A transaction for `user_id`'s reads. Raises ViewNotFoundError if the user has no key
    (deleted, ADR-0009).

    It runs at the database default, READ COMMITTED: each SELECT sees its own snapshot, so a
    command committing between two reads of one view can show half of its change (parked in
    STATUS.md)."""
    async with services.session_factory() as session, session.begin():
        key = await load_data_key(session, services.key_provider, user_id)
        now = services.clock.now()
        yield ViewContext(
            session=session,
            cipher=FieldCipher(key, user_id),
            files=FileCipher(key, user_id),
            now=now,
            today=now.astimezone(HELSINKI).date(),
        )


async def load_data_key(session: AsyncSession, provider: KeyProvider, user_id: UUID) -> DataKey:
    """The user's data key. Raises ViewNotFoundError if the user has none (deleted, ADR-0009)."""
    wrapped = await UserKeyRepository(session).get(user_id)
    if wrapped is None:
        raise ViewNotFoundError(f"no user {user_id}")
    return provider.unwrap(wrapped.wrapped, wrapped.key_version, user_id)


# Actions follow the lifecycles, which the commands check too; a test dispatches every listed
# action and every refused one per status, so the two can't drift apart.


def fact_actions(status: FactStatus) -> list[UserAction]:
    actions = []
    if FACT_LIFECYCLE.can_transition(status, FactStatus.CONFIRMED):
        actions.append(UserAction.CONFIRM_FACT)
    # correct_fact supersedes the fact it corrects.
    if FACT_LIFECYCLE.can_transition(status, FactStatus.SUPERSEDED):
        actions.append(UserAction.CORRECT_FACT)
    if FACT_LIFECYCLE.can_transition(status, FactStatus.DISMISSED):
        actions.append(UserAction.DISMISS_FACT)
    return actions


def deadline_actions(status: DeadlineStatus) -> list[UserAction]:
    actions = []
    if DEADLINE_LIFECYCLE.can_transition(status, DeadlineStatus.TRACKED):
        actions.append(UserAction.TRACK_DEADLINE)
    if DEADLINE_LIFECYCLE.can_transition(status, DeadlineStatus.DONE):
        actions.append(UserAction.COMPLETE_DEADLINE)
    if DEADLINE_LIFECYCLE.can_transition(status, DeadlineStatus.DISMISSED):
        actions.append(UserAction.DISMISS_DEADLINE)
    return actions


def finding_actions(status: FindingStatus) -> list[UserAction]:
    actions = []
    if FINDING_LIFECYCLE.can_transition(status, FindingStatus.ACCEPTED):
        actions.append(UserAction.ACCEPT_FINDING)
    if FINDING_LIFECYCLE.can_transition(status, FindingStatus.DISMISSED):
        actions.append(UserAction.DISMISS_FINDING)
    return actions


def document_actions(
    status: DocumentStatus, failure_reason: DocumentFailureReason | None
) -> list[UserAction]:
    # The review (`review_document`) answers a whole document; the detail view builds it.
    # A type intake doesn't read ends the same way when read again (ADR-0016): the command
    # would accept the retry, the view doesn't offer it.
    if failure_reason is DocumentFailureReason.UNSUPPORTED_TYPE:
        return []
    if DOCUMENT_LIFECYCLE.can_transition(status, DocumentStatus.RECEIVED):
        return [UserAction.RETRY_DOCUMENT]
    return []


def draft_next_statuses(status: DraftStatus) -> list[DraftStatus]:
    """Targets `advance_draft_status` accepts, in lifecycle order; `discard_draft` discards."""
    allowed = DRAFT_LIFECYCLE.allowed(status) - {DraftStatus.DISCARDED}
    return [target for target in DraftStatus if target in allowed]


def draft_actions(status: DraftStatus) -> list[UserAction]:
    actions = []
    # update_draft_fields edits a drafting draft, or returns a ready one to drafting.
    if status is DraftStatus.DRAFTING or DRAFT_LIFECYCLE.can_transition(
        status, DraftStatus.DRAFTING
    ):
        actions.append(UserAction.UPDATE_DRAFT_FIELDS)
    if draft_next_statuses(status):
        actions.append(UserAction.ADVANCE_DRAFT_STATUS)
    if DRAFT_LIFECYCLE.can_transition(status, DraftStatus.DISCARDED):
        actions.append(UserAction.DISCARD_DRAFT)
    return actions
