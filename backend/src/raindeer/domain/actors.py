"""Who issued a command (ADR-0008)."""

from enum import StrEnum


class ActorKind(StrEnum):
    USER = "user"
    # An agent acting inside the user's authenticated chat request.
    AGENT = "agent"
    # A worker job or internal service; never reachable over HTTP.
    SYSTEM = "system"
