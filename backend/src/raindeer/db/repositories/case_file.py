"""One repository per case table. The encrypted columns are listed per repository and must
match the `bytes` columns in `db.models.case_file` (tested)."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from raindeer.db.codec import to_json_value
from raindeer.db.models import Base
from raindeer.db.repositories._base import CaseRepository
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
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import FactStatus, FindingStatus

_tables = Base.metadata.tables


class DocumentRepository(CaseRepository[Document]):
    table = _tables["documents"]
    model = Document

    async def get_by_sha256(self, sha256: str) -> Document | None:
        """This user's document with this keyed file hash (unique per user, ADR-0015)."""
        return await self._one(self._select().where(self.table.c.sha256 == sha256))


class ExtractionRepository(CaseRepository[Extraction]):
    table = _tables["extractions"]
    model = Extraction
    encrypted_columns = frozenset({"payload", "validation_errors"})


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


class DecisionRepository(CaseRepository[Decision]):
    table = _tables["decisions"]
    model = Decision
    encrypted_columns = frozenset({"amount", "income_basis_monthly"})
    json_columns = frozenset({"legal_basis", "appeal", "corrected_fields"})
    period_columns = MappingProxyType({"period": "period"})


class BenefitRepository(CaseRepository[Benefit]):
    table = _tables["benefits"]
    model = Benefit
    encrypted_columns = frozenset({"amount_monthly"})
    json_columns = frozenset({"basis"})
    period_columns = MappingProxyType({"period": "period"})


class DeadlineRepository(CaseRepository[Deadline]):
    table = _tables["deadlines"]
    model = Deadline
    encrypted_columns = frozenset({"rule_inputs"})


class ObligationRepository(CaseRepository[Obligation]):
    table = _tables["obligations"]
    model = Obligation
    ref_columns = MappingProxyType({"source": "source"})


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


class ScenarioRepository(CaseRepository[Scenario]):
    table = _tables["scenarios"]
    model = Scenario
    encrypted_columns = frozenset({"inputs", "results"})


class DraftRepository(CaseRepository[Draft]):
    table = _tables["drafts"]
    model = Draft
    encrypted_columns = frozenset({"fields", "body", "translation"})
    ref_columns = MappingProxyType({"source_object": "source_object"})


class CitationRepository(CaseRepository[Citation]):
    table = _tables["citations"]
    model = Citation
    encrypted_columns = frozenset({"claim"})
    ref_columns = MappingProxyType({"owner": "owner"})


class NotificationRepository(CaseRepository[Notification]):
    table = _tables["notifications"]
    model = Notification
    ref_columns = MappingProxyType({"object_ref": "object"})


class ChatMessageRepository(CaseRepository[ChatMessage]):
    table = _tables["chat_messages"]
    model = ChatMessage
    encrypted_columns = frozenset({"content", "tool_calls"})
    ref_columns = MappingProxyType({"context_object": "context_object"})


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
    }
)
