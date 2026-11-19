"""Repositories: the only code that reads and writes case-file tables.

Every query is filtered by user, encrypted columns go through the user's `FieldCipher`, and
domain models go in and come out. Commands use them; tests may seed rows through them; routers,
tasks and agents may not. One read crosses users: the intake sweeper's ids and statuses
(`intake.py`, ADR-0015).
"""

from raindeer.db.repositories._base import CaseRepository, NotFoundError, StoredRowError
from raindeer.db.repositories.case_file import (
    CASE_REPOSITORIES,
    BenefitRepository,
    ChatMessageRepository,
    CitationRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    ExplanationRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
    NotificationRepository,
    ObligationRepository,
    ScenarioRepository,
)
from raindeer.db.repositories.users import EventRepository, UserKeyRepository, UserRepository

__all__ = [
    "CASE_REPOSITORIES",
    "BenefitRepository",
    "CaseRepository",
    "ChatMessageRepository",
    "CitationRepository",
    "DeadlineRepository",
    "DecisionRepository",
    "DocumentRepository",
    "DraftRepository",
    "EventRepository",
    "ExplanationRepository",
    "ExtractionRepository",
    "FactRepository",
    "FindingRepository",
    "NotFoundError",
    "NotificationRepository",
    "ObligationRepository",
    "ScenarioRepository",
    "StoredRowError",
    "UserKeyRepository",
    "UserRepository",
]
