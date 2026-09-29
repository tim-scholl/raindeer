"""One repository per case table. The encrypted columns are listed per repository and must
match the `bytes` columns in `db.models.case_file` (tested)."""

from types import MappingProxyType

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

_tables = Base.metadata.tables


class DocumentRepository(CaseRepository[Document]):
    table = _tables["documents"]
    model = Document


class ExtractionRepository(CaseRepository[Extraction]):
    table = _tables["extractions"]
    model = Extraction
    encrypted_columns = frozenset({"payload", "validation_errors"})


class FactRepository(CaseRepository[Fact]):
    table = _tables["facts"]
    model = Fact
    encrypted_columns = frozenset({"value"})


class DecisionRepository(CaseRepository[Decision]):
    table = _tables["decisions"]
    model = Decision
    encrypted_columns = frozenset({"amount"})
    json_columns = frozenset({"legal_basis", "appeal"})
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
