"""The export bundle of `export_case_file`: every object the user owns, decrypted.

Read in one transaction that holds off the user's commands, so the bundle shows no command
half-applied. Left out: the wrapped data key, the Keycloak subject, and the events' payload
hashes and idempotency keys (internal integrity data, meaningless without the key).
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime

from raindeer.db.repositories import CASE_REPOSITORIES, EventRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import Locale
from raindeer.domain.models import (
    Benefit,
    ChatMessage,
    Citation,
    Deadline,
    Decision,
    Document,
    Draft,
    Extraction,
    Fact,
    Finding,
    Notification,
    Obligation,
    Scenario,
)
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import UserStatus
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError

# Changes whenever a field is added, removed or changes meaning.
EXPORT_SCHEMA_VERSION: Literal["2"] = "2"


class ExportedUser(ViewModel):
    id: UUID
    locale: Locale
    plain_language: bool
    status: UserStatus
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ExportedEvent(ViewModel):
    id: UUID
    command: str
    actor_kind: ActorKind
    # The user's own id, an agent's name or a system job's name.
    actor_id: str
    correlation_id: UUID
    result: list[ResultRef]
    created_at: AwareDatetime


class ExportedObjects(ViewModel):
    """One list per case table, named like the table."""

    documents: list[Document]
    extractions: list[Extraction]
    facts: list[Fact]
    decisions: list[Decision]
    benefits: list[Benefit]
    deadlines: list[Deadline]
    obligations: list[Obligation]
    findings: list[Finding]
    scenarios: list[Scenario]
    drafts: list[Draft]
    citations: list[Citation]
    notifications: list[Notification]
    chat_messages: list[ChatMessage]


class ExportBundle(ViewModel):
    schema_version: Literal["2"]
    exported_at: AwareDatetime
    user: ExportedUser
    objects: ExportedObjects
    events: list[ExportedEvent]


class ExportResult(ViewModel):
    """The response of `POST /v1/commands/export_case_file`: the command's result and the
    bundle (ADR-0008: the one command whose response carries values)."""

    event_id: UUID
    replayed: bool
    bundle: ExportBundle


# The user-owned tables the bundle covers; user_keys is left out on purpose (tested).
EXPORTED_TABLES = frozenset({*ExportedObjects.model_fields, "events"})


async def load_export(ctx: ViewContext, exported_at: datetime) -> ExportBundle:
    user_id = ctx.cipher.user_id
    user = await UserRepository(ctx.session).get_for_share(user_id)
    if user is None or user.locale is None or user.plain_language is None:
        # Deleted after the key was read: the tombstone has no preferences.
        raise ViewNotFoundError(f"no user {user_id}")
    objects = {
        repository.table.name: await ctx.repo(repository).list()
        for repository in CASE_REPOSITORIES.values()
    }
    events = await EventRepository(ctx.session, user_id).list()
    return ExportBundle(
        schema_version=EXPORT_SCHEMA_VERSION,
        exported_at=exported_at,
        user=ExportedUser(
            id=user.id,
            locale=user.locale,
            plain_language=user.plain_language,
            status=user.status,
            created_at=user.created_at,
            updated_at=user.updated_at,
        ),
        objects=ExportedObjects.model_validate(objects),
        events=[
            ExportedEvent(
                id=event.id,
                command=event.command,
                actor_kind=event.actor_kind,
                actor_id=event.actor_id,
                correlation_id=event.correlation_id,
                result=list(event.result),
                created_at=event.created_at,
            )
            for event in events
        ],
    )
