"""Typed references between case-file objects."""

from enum import StrEnum
from uuid import UUID

from raindeer.domain.base import DomainModel


class ObjectType(StrEnum):
    USER = "user"
    DOCUMENT = "document"
    EXTRACTION = "extraction"
    FACT = "fact"
    DECISION = "decision"
    BENEFIT = "benefit"
    DEADLINE = "deadline"
    OBLIGATION = "obligation"
    FINDING = "finding"
    SCENARIO = "scenario"
    DRAFT = "draft"
    CITATION = "citation"
    EVENT = "event"
    NOTIFICATION = "notification"
    CHAT_MESSAGE = "chat_message"
    EXPLANATION = "explanation"


class ObjectRef(DomainModel):
    type: ObjectType
    id: UUID


class ResultRef(DomainModel):
    """An object a command created or changed, as stored in the event (ADR-0008)."""

    type: ObjectType
    id: UUID
    status: str
