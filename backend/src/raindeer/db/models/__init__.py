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
    ExtractionRow,
    FactRow,
    FindingRow,
    NotificationRow,
    ObligationRow,
    ScenarioRow,
)
from raindeer.db.models.events import EventRow
from raindeer.db.models.users import UserKeyRow, UserRow

__all__ = [
    "Base",
    "BenefitRow",
    "ChatMessageRow",
    "CitationRow",
    "DeadlineRow",
    "DecisionRow",
    "DocumentRow",
    "DraftRow",
    "EventRow",
    "ExtractionRow",
    "FactRow",
    "FindingRow",
    "NotificationRow",
    "ObligationRow",
    "ScenarioRow",
    "UserKeyRow",
    "UserRow",
    "include_in_migrations",
]
