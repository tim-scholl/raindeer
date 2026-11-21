"""One repository per case table. The encrypted columns are listed per repository and must
match the `bytes` columns in `db.models.case_file` (tested)."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from types import MappingProxyType
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from raindeer.db.codec import to_json_value
from raindeer.db.models import Base
from raindeer.db.repositories._base import CaseRepository, NotFoundError
from raindeer.domain.chat import ChatAgent
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import FindingKind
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
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    ExplanationStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
)

_tables = Base.metadata.tables


class DocumentRepository(CaseRepository[Document]):
    table = _tables["documents"]
    model = Document

    async def get_by_sha256(self, sha256: str) -> Document | None:
        """This user's document with this keyed file hash (unique per user, ADR-0015)."""
        return await self._one(self._select().where(self.table.c.sha256 == sha256))

    async def attention_dismissed(self) -> dict[UUID, datetime]:
        """The documents the user took off Now and when (task 13.1), kept apart from the domain
        `Document` so what the agents' tools serve doesn't change."""
        statement = select(self.table.c.id, self.table.c.attention_dismissed_at).where(
            self.table.c.user_id == self.user_id,
            self.table.c.attention_dismissed_at.is_not(None),
        )
        result = await self._session.execute(statement)
        return {row.id: row.attention_dismissed_at for row in result}

    async def set_attention_dismissed(self, id: UUID, at: datetime | None) -> None:
        """Set (or, with None, clear) the mark. Raises NotFoundError for another user's row."""
        result = await self._session.execute(
            update(self.table)
            .where(self.table.c.id == id, self.table.c.user_id == self.user_id)
            .values(attention_dismissed_at=at)
            .returning(self.table.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no {self.table.name} row {id} for this user")

    def _to_model(self, row: dict[str, Any]) -> Document:
        row.pop("attention_dismissed_at", None)
        return super()._to_model(row)


class ExtractionRepository(CaseRepository[Extraction]):
    table = _tables["extractions"]
    model = Extraction
    encrypted_columns = frozenset({"payload", "validation_errors"})

    async def latest_for_document(self, document_id: UUID) -> Extraction | None:
        """The document's most recent extraction (a retried intake records another)."""
        statement = (
            self._select()
            .where(self.table.c.document_id == document_id)
            .order_by(self.table.c.id.desc())
            .limit(1)
        )
        return await self._one(statement)


class FactRepository(CaseRepository[Fact]):
    table = _tables["facts"]
    model = Fact
    encrypted_columns = frozenset({"value"})

    async def list_open_for_update(self, key: str) -> list[Fact]:
        """This key's proposed and confirmed facts in creation order, locked (ADR-0008)."""
        open_statuses = [FactStatus.PROPOSED.value, FactStatus.CONFIRMED.value]
        statement = (
            self._select()
            .where(self.table.c.key == key, self.table.c.status.in_(open_statuses))
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def list_proposed_from_document_for_update(self, document_id: UUID) -> list[Fact]:
        """The proposed facts read from this document, in creation order, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.status == FactStatus.PROPOSED.value,
                self.table.c.source_type == ProvenanceKind.DOCUMENT.value,
                self.table.c.source_id == document_id,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


class DecisionRepository(CaseRepository[Decision]):
    table = _tables["decisions"]
    model = Decision
    encrypted_columns = frozenset({"amount", "income_basis_monthly"})
    json_columns = frozenset({"legal_basis", "appeal", "corrected_fields"})
    period_columns = MappingProxyType({"period": "period"})

    async def list_proposed_for_document_for_update(self, document_id: UUID) -> list[Decision]:
        """The document's proposed decisions (one per period row), in creation order, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.document_id == document_id,
                self.table.c.status == DecisionStatus.PROPOSED.value,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def list_active_for_update(self) -> list[Decision]:
        """The user's active decisions in creation order, locked."""
        statement = (
            self._select()
            .where(self.table.c.status == DecisionStatus.ACTIVE.value)
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


class BenefitRepository(CaseRepository[Benefit]):
    table = _tables["benefits"]
    model = Benefit
    encrypted_columns = frozenset({"amount_monthly", "trace"})
    json_columns = frozenset({"basis"})
    period_columns = MappingProxyType({"period": "period"})


class DeadlineRepository(CaseRepository[Deadline]):
    table = _tables["deadlines"]
    model = Deadline
    encrypted_columns = frozenset({"rule_inputs"})

    async def list_tracked_due_before_for_update(self, day: date) -> list[Deadline]:
        """The user's tracked deadlines due before `day`, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.status == DeadlineStatus.TRACKED.value,
                self.table.c.due_date < day,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


class ObligationRepository(CaseRepository[Obligation]):
    table = _tables["obligations"]
    model = Obligation
    ref_columns = MappingProxyType({"source": "source"})

    async def list_due_before_for_update(self, day: date) -> list[Obligation]:
        """The user's active obligations whose next due date is before `day`, locked; one
        without a next due date isn't among them."""
        statement = (
            self._select()
            .where(
                self.table.c.status == ObligationStatus.ACTIVE.value,
                self.table.c.next_due < day,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


class FindingRepository(CaseRepository[Finding]):
    table = _tables["findings"]
    model = Finding
    encrypted_columns = frozenset({"payload", "title", "body"})
    json_columns = frozenset({"related_objects"})

    async def list_new_about_for_update(self, about: ObjectRef) -> list[Finding]:
        """Findings still in the inbox that list `about` as a related object, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.status == FindingStatus.NEW.value,
                self.table.c.related_objects.contains([to_json_value(about)]),
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def list_of_kind(self, kind: FindingKind) -> list[Finding]:
        """Findings of `kind` in any status, in creation order."""
        statement = self._select().where(self.table.c.kind == kind.value).order_by(self.table.c.id)
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def list_new_of_kind_for_update(self, kind: FindingKind) -> list[Finding]:
        """Findings of `kind` still in the inbox, in creation order, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.status == FindingStatus.NEW.value,
                self.table.c.kind == kind.value,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


class ScenarioRepository(CaseRepository[Scenario]):
    table = _tables["scenarios"]
    model = Scenario
    encrypted_columns = frozenset({"inputs", "results"})


class DraftRepository(CaseRepository[Draft]):
    table = _tables["drafts"]
    model = Draft
    encrypted_columns = frozenset({"fields", "body", "translation", "drafted"})
    ref_columns = MappingProxyType({"source_object": "source_object"})


class CitationRepository(CaseRepository[Citation]):
    table = _tables["citations"]
    model = Citation
    encrypted_columns = frozenset({"claim"})
    ref_columns = MappingProxyType({"owner": "owner"})

    async def delete_owned(self, owner: ObjectRef, ids: Collection[UUID]) -> None:
        """Delete the owner's citations among `ids`: a drafted field the user edited, or one the
        drafter writes again, drops its claims and their citations (ADR-0025)."""
        if not ids:
            return
        await self._session.execute(
            delete(self.table).where(
                self.table.c.user_id == self.user_id,
                self.table.c.owner_type == owner.type.value,
                self.table.c.owner_id == owner.id,
                self.table.c.id.in_(list(ids)),
            )
        )


class NotificationRepository(CaseRepository[Notification]):
    table = _tables["notifications"]
    model = Notification
    ref_columns = MappingProxyType({"object_ref": "object"})

    async def add_if_absent(self, notification: Notification) -> bool:
        """Add `notification` unless the object already has one on that channel at that time,
        in any status (ADR-0019: scheduling is idempotent). True if it was added."""
        statement = (
            insert(self.table)
            .values(self._to_row(notification))
            .on_conflict_do_nothing(
                index_elements=["user_id", "object_type", "object_id", "channel", "send_at"]
            )
            .returning(self.table.c.id)
        )
        return (await self._session.execute(statement)).first() is not None

    async def list_scheduled_about_for_update(self, about: ObjectRef) -> list[Notification]:
        """The object's notifications not yet sent or cancelled, in creation order, locked."""
        statement = (
            self._select()
            .where(
                self.table.c.status == NotificationStatus.SCHEDULED.value,
                self.table.c.object_type == about.type.value,
                self.table.c.object_id == about.id,
            )
            .order_by(self.table.c.id)
            .with_for_update()
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]


@dataclass(frozen=True)
class ChatThreadRow:
    thread_id: UUID
    context_object: ObjectRef | None
    agent: ChatAgent
    message_count: int
    created_at: datetime
    last_message_at: datetime


class ChatMessageRepository(CaseRepository[ChatMessage]):
    table = _tables["chat_messages"]
    model = ChatMessage
    encrypted_columns = frozenset({"content", "tool_calls"})
    ref_columns = MappingProxyType({"context_object": "context_object"})

    async def thread_of(self, correlation_id: UUID) -> UUID | None:
        """The thread of the chat turn whose commands carry `correlation_id`; None outside a
        chat, and None if it names more than one thread, so a caller fails closed. A turn's
        messages are written with its correlation id (ADR-0025, 2026-11-03)."""
        events = _tables["events"]
        statement = (
            select(self.table.c.thread_id)
            .distinct()
            .join(
                events,
                (events.c.user_id == self.table.c.user_id)
                & (events.c.id == self.table.c.origin_event_id),
            )
            .where(self.table.c.user_id == self.user_id, events.c.correlation_id == correlation_id)
            .limit(2)
        )
        threads: list[UUID] = list((await self._session.execute(statement)).scalars())
        return threads[0] if len(threads) == 1 else None

    async def in_thread(self, thread_id: UUID) -> list[ChatMessage]:
        """The thread's messages, oldest first (UUIDv7 ids sort by time)."""
        statement = (
            self._select().where(self.table.c.thread_id == thread_id).order_by(self.table.c.id)
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def first_in_thread(self, thread_id: UUID) -> ChatMessage | None:
        """The message that started the thread: it holds the thread's context."""
        statement = (
            self._select()
            .where(self.table.c.thread_id == thread_id)
            .order_by(self.table.c.id)
            .limit(1)
        )
        return await self._one(statement)

    async def of_turn(self, thread_id: UUID, correlation_id: UUID) -> list[ChatMessage]:
        """The messages one chat turn wrote in its thread (its question, then its answer once
        recorded): the commands of a turn share its correlation id (ADR-0023)."""
        events = _tables["events"]
        statement = (
            self._select()
            .join(
                events,
                (events.c.user_id == self.table.c.user_id)
                & (events.c.id == self.table.c.origin_event_id),
            )
            .where(self.table.c.thread_id == thread_id, events.c.correlation_id == correlation_id)
            .order_by(self.table.c.id)
        )
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    async def threads(
        self, context: ObjectRef | None = None, agent: ChatAgent | None = None
    ) -> list[ChatThreadRow]:
        """One row per thread, most recently active first; only the threads on `context`, and
        only those `agent` answers, when given. Counts and times only: no message is
        decrypted."""
        c = self.table.c
        statement = (
            select(
                c.thread_id,
                c.context_object_type,
                c.context_object_id,
                c.agent,
                func.count().label("message_count"),
                func.min(c.created_at).label("created_at"),
                func.max(c.created_at).label("last_message_at"),
            )
            .where(c.user_id == self.user_id)
            .group_by(c.thread_id, c.context_object_type, c.context_object_id, c.agent)
            .order_by(func.max(c.created_at).desc(), c.thread_id.desc())
        )
        if context is not None:
            statement = statement.where(
                c.context_object_type == context.type.value, c.context_object_id == context.id
            )
        if agent is not None:
            statement = statement.where(c.agent == agent.value)
        rows = (await self._session.execute(statement)).mappings()
        return [
            ChatThreadRow(
                thread_id=row["thread_id"],
                context_object=None
                if row["context_object_type"] is None
                else ObjectRef(type=row["context_object_type"], id=row["context_object_id"]),
                agent=ChatAgent(row["agent"]),
                message_count=row["message_count"],
                created_at=row["created_at"],
                last_message_at=row["last_message_at"],
            )
            for row in rows
        ]


class ExplanationRepository(CaseRepository[Explanation]):
    table = _tables["explanations"]
    model = Explanation
    encrypted_columns = frozenset({"content"})

    async def current_for_update(
        self, decision_id: UUID, locale: str, prompt_version: str
    ) -> Explanation | None:
        """The decision's `preparing` or `ready` explanation in this locale and prompt version,
        locked; at most one exists (a partial unique index, ADR-0024)."""
        statement = (
            self._select()
            .where(
                self.table.c.decision_id == decision_id,
                self.table.c.locale == locale,
                self.table.c.prompt_version == prompt_version,
                self.table.c.status.in_(
                    [ExplanationStatus.PREPARING.value, ExplanationStatus.READY.value]
                ),
            )
            .with_for_update()
        )
        return await self._one(statement)

    async def newest(
        self, decision_id: UUID, locale: str, prompt_version: str
    ) -> Explanation | None:
        """The decision's latest explanation in this locale and prompt version, in any status
        (UUIDv7 ids sort by time)."""
        statement = (
            self._select()
            .where(
                self.table.c.decision_id == decision_id,
                self.table.c.locale == locale,
                self.table.c.prompt_version == prompt_version,
            )
            .order_by(self.table.c.id.desc())
            .limit(1)
        )
        return await self._one(statement)


# The repository of each case object type: export reads every one, provenance looks objects up.
CASE_REPOSITORIES: Mapping[ObjectType, type[CaseRepository[Any]]] = MappingProxyType(
    {
        ObjectType.DOCUMENT: DocumentRepository,
        ObjectType.EXTRACTION: ExtractionRepository,
        ObjectType.FACT: FactRepository,
        ObjectType.DECISION: DecisionRepository,
        ObjectType.BENEFIT: BenefitRepository,
        ObjectType.DEADLINE: DeadlineRepository,
        ObjectType.OBLIGATION: ObligationRepository,
        ObjectType.FINDING: FindingRepository,
        ObjectType.SCENARIO: ScenarioRepository,
        ObjectType.DRAFT: DraftRepository,
        ObjectType.CITATION: CitationRepository,
        ObjectType.NOTIFICATION: NotificationRepository,
        ObjectType.CHAT_MESSAGE: ChatMessageRepository,
        ObjectType.EXPLANATION: ExplanationRepository,
    }
)
