"""Allowed status transitions, as data. Commands call `transition`; a refusal maps to 409."""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    DraftTextStatus,
    ExplanationStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
)


class InvalidTransition(Exception):
    def __init__(self, lifecycle: str, source: StrEnum, target: StrEnum) -> None:
        super().__init__(f"{lifecycle}: {source} -> {target} is not allowed")
        self.lifecycle = lifecycle
        self.source = source
        self.target = target


class Lifecycle[S: StrEnum]:
    """A transition table over one status enum. Every status must be listed; terminal ones
    map to an empty set."""

    def __init__(self, name: str, status_type: type[S], table: Mapping[S, frozenset[S]]) -> None:
        missing = set(status_type) - set(table)
        if missing:
            raise ValueError(f"{name}: statuses missing from the table: {sorted(missing)}")
        for source, targets in table.items():
            for status in (source, *targets):
                if not isinstance(status, status_type):
                    raise TypeError(f"{name}: {status!r} is not a {status_type.__name__}")
        self.name = name
        self.status_type = status_type
        self._table: Mapping[S, frozenset[S]] = MappingProxyType(dict(table))

    def allowed(self, source: S) -> frozenset[S]:
        self._check(source)
        return self._table[source]

    def can_transition(self, source: S, target: S) -> bool:
        self._check(target)
        return target in self.allowed(source)

    def transition(self, source: S, target: S) -> S:
        if not self.can_transition(source, target):
            raise InvalidTransition(self.name, source, target)
        return target

    def is_terminal(self, status: S) -> bool:
        return not self.allowed(status)

    def _check(self, status: S) -> None:
        # Guards against passing a status of another enum; StrEnum members compare as strings.
        if not isinstance(status, self.status_type):
            raise TypeError(f"{self.name}: {status!r} is not a {self.status_type.__name__}")


_F = FactStatus
FACT_LIFECYCLE = Lifecycle(
    "fact",
    FactStatus,
    {
        _F.PROPOSED: frozenset({_F.CONFIRMED, _F.DISMISSED, _F.SUPERSEDED}),
        # correct_fact supersedes the old fact and creates a new confirmed one.
        _F.CONFIRMED: frozenset({_F.SUPERSEDED}),
        _F.DISMISSED: frozenset(),
        _F.SUPERSEDED: frozenset(),
    },
)

_DL = DeadlineStatus
DEADLINE_LIFECYCLE = Lifecycle(
    "deadline",
    DeadlineStatus,
    {
        _DL.PROPOSED: frozenset({_DL.TRACKED, _DL.DISMISSED}),
        _DL.TRACKED: frozenset({_DL.DONE, _DL.MISSED, _DL.DISMISSED}),
        _DL.DISMISSED: frozenset(),
        _DL.DONE: frozenset(),
        # complete_deadline: the user acted after all (ADR-0018).
        _DL.MISSED: frozenset({_DL.DONE}),
    },
)

_OB = ObligationStatus
OBLIGATION_LIFECYCLE = Lifecycle(
    "obligation",
    ObligationStatus,
    {
        # end_obligation; nothing reactivates one (ADR-0019).
        _OB.ACTIVE: frozenset({_OB.ENDED}),
        _OB.ENDED: frozenset(),
    },
)

_NO = NotificationStatus
NOTIFICATION_LIFECYCLE = Lifecycle(
    "notification",
    NotificationStatus,
    {
        # The reminder job sends or cancels it; resolving its object cancels it (ADR-0019).
        _NO.SCHEDULED: frozenset({_NO.SENT, _NO.CANCELLED}),
        _NO.SENT: frozenset(),
        _NO.CANCELLED: frozenset(),
    },
)

_FI = FindingStatus
FINDING_LIFECYCLE = Lifecycle(
    "finding",
    FindingStatus,
    {
        _FI.NEW: frozenset({_FI.ACCEPTED, _FI.DISMISSED}),
        _FI.ACCEPTED: frozenset(),
        _FI.DISMISSED: frozenset(),
    },
)

_DR = DraftStatus
DRAFT_LIFECYCLE = Lifecycle(
    "draft",
    DraftStatus,
    {
        _DR.DRAFTING: frozenset({_DR.READY, _DR.DISCARDED}),
        _DR.READY: frozenset({_DR.DRAFTING, _DR.SUBMITTED, _DR.DISCARDED}),
        _DR.SUBMITTED: frozenset({_DR.AWAITING}),
        _DR.AWAITING: frozenset({_DR.ANSWERED}),
        _DR.ANSWERED: frozenset(),
        _DR.DISCARDED: frozenset(),
    },
)

_DO = DocumentStatus
DOCUMENT_LIFECYCLE = Lifecycle(
    "document",
    DocumentStatus,
    {
        _DO.RECEIVED: frozenset({_DO.PARSING, _DO.FAILED}),
        _DO.PARSING: frozenset({_DO.EXTRACTED, _DO.FAILED}),
        _DO.EXTRACTED: frozenset({_DO.REVIEWED, _DO.FAILED}),
        _DO.REVIEWED: frozenset(),
        # A retry queues the document again (ADR-0015).
        _DO.FAILED: frozenset({_DO.RECEIVED}),
    },
)

_DE = DecisionStatus
DECISION_LIFECYCLE = Lifecycle(
    "decision",
    DecisionStatus,
    {
        # Only the user's review makes a decision read from a document active (ADR-0016).
        _DE.PROPOSED: frozenset({_DE.ACTIVE, _DE.DISMISSED}),
        _DE.ACTIVE: frozenset({_DE.SUPERSEDED}),
        _DE.DISMISSED: frozenset(),
        _DE.SUPERSEDED: frozenset(),
    },
)

_SC = ScenarioStatus
SCENARIO_LIFECYCLE = Lifecycle(
    "scenario",
    ScenarioStatus,
    {
        _SC.SAVED: frozenset({_SC.CONFIRMED}),
        _SC.CONFIRMED: frozenset(),
    },
)

_EX = ExplanationStatus
EXPLANATION_LIFECYCLE = Lifecycle(
    "explanation",
    ExplanationStatus,
    {
        # record_explanation; asking again after `failed` starts a new explanation (ADR-0024).
        _EX.PREPARING: frozenset({_EX.READY, _EX.FAILED}),
        _EX.READY: frozenset(),
        _EX.FAILED: frozenset(),
    },
)

_DT = DraftTextStatus
DRAFT_TEXT_LIFECYCLE = Lifecycle(
    "draft text",
    DraftTextStatus,
    {
        # generate_draft_text asks; record_draft_text stores the outcome. Asking again after
        # `ready` or `failed` runs the drafter again (ADR-0025 amendment 2026-11-02).
        _DT.NONE: frozenset({_DT.PREPARING}),
        _DT.PREPARING: frozenset({_DT.READY, _DT.FAILED}),
        _DT.READY: frozenset({_DT.PREPARING}),
        _DT.FAILED: frozenset({_DT.PREPARING}),
    },
)
