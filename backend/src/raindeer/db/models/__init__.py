"""SQLAlchemy table models. Importing this package registers every table on `Base.metadata`."""

from raindeer.db.models.base import Base, include_in_migrations
from raindeer.db.models.case_file import (
    BenefitRow,
    ChatMessageRow,
    CitationRow,
    DeadlineRow,
    DecisionRow,
    DocumentRow,
    DraftRow,
    ExplanationRow,
    ExtractionRow,
    FactRow,
    FindingRow,
    NotificationRow,
    ObligationRow,
    ScenarioRow,
)
from raindeer.db.models.corpus import (
    ChunkRow,
    CorpusEventRow,
    LegalDocumentRow,
    LegalSectionRow,
    LegalVersionRow,
    ParameterRow,
    SectionRefRow,
    SectionVersionRow,
    SectionVersionSourceRow,
)
from raindeer.db.models.events import EventRow
from raindeer.db.models.users import UserKeyRow, UserRow

__all__ = [
    "Base",
    "BenefitRow",
    "ChatMessageRow",
    "ChunkRow",
    "CitationRow",
    "CorpusEventRow",
    "DeadlineRow",
    "DecisionRow",
    "DocumentRow",
    "DraftRow",
    "EventRow",
    "ExplanationRow",
    "ExtractionRow",
    "FactRow",
    "FindingRow",
    "LegalDocumentRow",
    "LegalSectionRow",
    "LegalVersionRow",
    "NotificationRow",
    "ObligationRow",
    "ParameterRow",
    "ScenarioRow",
    "SectionRefRow",
    "SectionVersionRow",
    "SectionVersionSourceRow",
    "UserKeyRow",
    "UserRow",
    "include_in_migrations",
]
