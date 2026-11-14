"""The export bundle of `export_case_file`: every object the user owns, decrypted.

Read in one transaction that holds off the user's commands, so the bundle shows no command
half-applied. Left out: the wrapped data key, the Keycloak subject, and the events' payload
hashes and idempotency keys (internal integrity data, meaningless without the key).
"""

import base64
from datetime import datetime
from typing import Literal
from uuid import UUID

import structlog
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
    Explanation,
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
from raindeer.queries.documents import read_document_file
from raindeer.storage import DocumentStore

logger = structlog.get_logger(__name__)

# Changes whenever a field is added, removed or changes meaning.
EXPORT_SCHEMA_VERSION: Literal["8"] = "8"


class ExportedUser(ViewModel):
    id: UUID
    locale: Locale
    plain_language: bool
    email_reminders: bool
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
    # With their traces since schema version 7 (task 6.1).
    benefits: list[Benefit]
    deadlines: list[Deadline]
    obligations: list[Obligation]
    findings: list[Finding]
    scenarios: list[Scenario]
    drafts: list[Draft]
    citations: list[Citation]
    notifications: list[Notification]
    # With their agent, and a What if answer's simulations and AI estimates, since schema
    # version 8 (task 11.3, ADR-0033).
    chat_messages: list[ChatMessage]
    # Since schema version 4 (task 7.12).
    explanations: list[Explanation]


class ExportedFile(ViewModel):
    """A document's original file. `data` is the file base64-encoded, null when its object is
    gone from the store."""

    document_id: UUID
    mime: str
    data: str | None


class ExportBundle(ViewModel):
    schema_version: Literal["8"]
    exported_at: AwareDatetime
    user: ExportedUser
    objects: ExportedObjects
    events: list[ExportedEvent]
    # One per document, in the order of `objects.documents` (owner, 2026-10-13: base64 in the
    # JSON bundle, not a zip).
    files: list[ExportedFile]


class ExportResult(ViewModel):
    """The response of `POST /v1/commands/export_case_file`: the command's result and the
    bundle (ADR-0008: the one command whose response carries values)."""

    event_id: UUID
    replayed: bool
    bundle: ExportBundle


# The user-owned tables the bundle covers; user_keys is left out on purpose (tested).
EXPORTED_TABLES = frozenset({*ExportedObjects.model_fields, "events"})


async def load_export(
    ctx: ViewContext, exported_at: datetime, store: DocumentStore
) -> ExportBundle:
    """Raises the store's `StorageError` when a file can't be read."""
    user_id = ctx.cipher.user_id
    user = await UserRepository(ctx.session).get_for_share(user_id)
    if (
        user is None
        or user.locale is None
        or user.plain_language is None
        or user.email_reminders is None
    ):
        # Deleted after the key was read: the tombstone has no preferences.
        raise ViewNotFoundError(f"no user {user_id}")
    objects = {
        repository.table.name: await ctx.repo(repository).list()
        for repository in CASE_REPOSITORIES.values()
    }
    events = await EventRepository(ctx.session, user_id).list()
    exported = ExportedObjects.model_validate(objects)
    files = [await _exported_file(ctx, store, document) for document in exported.documents]
    return ExportBundle(
        schema_version=EXPORT_SCHEMA_VERSION,
        exported_at=exported_at,
        user=ExportedUser(
            id=user.id,
            locale=user.locale,
            plain_language=user.plain_language,
            email_reminders=user.email_reminders,
            status=user.status,
            created_at=user.created_at,
            updated_at=user.updated_at,
        ),
        objects=exported,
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
        files=files,
    )


async def _exported_file(
    ctx: ViewContext, store: DocumentStore, document: Document
) -> ExportedFile:
    data = await read_document_file(ctx, store, document)
    if data is None:
        logger.warning("export_file_missing", document_id=str(document.id))
    return ExportedFile(
        document_id=document.id,
        mime=document.mime,
        data=None if data is None else base64.b64encode(data).decode("ascii"),
    )
