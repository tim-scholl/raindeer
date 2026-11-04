"""Status transitions: every (from, to) pair is checked against an explicit table."""

from enum import StrEnum
from itertools import product
from typing import Any

import pytest

from raindeer.domain.lifecycles import (
    DEADLINE_LIFECYCLE,
    DECISION_LIFECYCLE,
    DOCUMENT_LIFECYCLE,
    DRAFT_LIFECYCLE,
    FACT_LIFECYCLE,
    FINDING_LIFECYCLE,
    NOTIFICATION_LIFECYCLE,
    OBLIGATION_LIFECYCLE,
    SCENARIO_LIFECYCLE,
    InvalidTransition,
    Lifecycle,
)
from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
)

# Written out independently of the implementation, so a changed table fails here.
EXPECTED: dict[str, tuple[Lifecycle[Any], set[tuple[str, str]]]] = {
    "fact": (
        FACT_LIFECYCLE,
        {
            ("proposed", "confirmed"),
            ("proposed", "dismissed"),
            ("proposed", "superseded"),
            ("confirmed", "superseded"),
        },
    ),
    "deadline": (
        DEADLINE_LIFECYCLE,
        {
            ("proposed", "tracked"),
            ("proposed", "dismissed"),
            ("tracked", "done"),
            ("tracked", "missed"),
            ("tracked", "dismissed"),
            # ADR-0018: complete_deadline on a missed deadline records that the user acted.
            ("missed", "done"),
        },
    ),
    "obligation": (
        OBLIGATION_LIFECYCLE,
        {("active", "ended")},
    ),
    "notification": (
        NOTIFICATION_LIFECYCLE,
        # The sending job marks it sent or cancels it; resolving its object cancels it.
        {("scheduled", "sent"), ("scheduled", "cancelled")},
    ),
    "finding": (
        FINDING_LIFECYCLE,
        {("new", "accepted"), ("new", "dismissed")},
    ),
    "draft": (
        DRAFT_LIFECYCLE,
        {
            ("drafting", "ready"),
            ("ready", "drafting"),
            ("ready", "submitted"),
            ("submitted", "awaiting"),
            ("awaiting", "answered"),
            # discard_draft (ADR-0025): only a draft that hasn't been sent.
            ("drafting", "discarded"),
            ("ready", "discarded"),
        },
    ),
    "document": (
        DOCUMENT_LIFECYCLE,
        {
            ("received", "parsing"),
            ("parsing", "extracted"),
            ("extracted", "reviewed"),
            ("received", "failed"),
            ("parsing", "failed"),
            ("extracted", "failed"),
            # A retry goes back to the queue (ADR-0015).
            ("failed", "received"),
        },
    ),
    "decision": (
        DECISION_LIFECYCLE,
        {
            ("proposed", "active"),
            ("proposed", "dismissed"),
            ("active", "superseded"),
        },
    ),
    "scenario": (
        SCENARIO_LIFECYCLE,
        {("saved", "confirmed")},
    ),
}

ALL_PAIRS = [
    pytest.param(
        lifecycle,
        source,
        target,
        (source.value, target.value) in allowed,
        id=f"{name}:{source}->{target}",
    )
    for name, (lifecycle, allowed) in EXPECTED.items()
    for source, target in product(lifecycle.status_type, repeat=2)
]


@pytest.mark.parametrize(("lifecycle", "source", "target", "allowed"), ALL_PAIRS)
def test_every_pair(
    lifecycle: Lifecycle[Any], source: StrEnum, target: StrEnum, allowed: bool
) -> None:
    assert lifecycle.can_transition(source, target) is allowed
    if allowed:
        assert lifecycle.transition(source, target) is target
    else:
        with pytest.raises(InvalidTransition) as raised:
            lifecycle.transition(source, target)
        assert raised.value.source is source
        assert raised.value.target is target


@pytest.mark.parametrize("name", EXPECTED)
def test_expected_pairs_name_real_statuses(name: str) -> None:
    # A renamed status would otherwise leave a stale pair that silently never matches.
    lifecycle, allowed = EXPECTED[name]
    values = {status.value for status in lifecycle.status_type}
    assert {status for pair in allowed for status in pair} <= values


def test_status_types_match() -> None:
    assert FACT_LIFECYCLE.status_type is FactStatus
    assert DEADLINE_LIFECYCLE.status_type is DeadlineStatus
    assert OBLIGATION_LIFECYCLE.status_type is ObligationStatus
    assert NOTIFICATION_LIFECYCLE.status_type is NotificationStatus
    assert FINDING_LIFECYCLE.status_type is FindingStatus
    assert DRAFT_LIFECYCLE.status_type is DraftStatus
    assert DOCUMENT_LIFECYCLE.status_type is DocumentStatus
    assert DECISION_LIFECYCLE.status_type is DecisionStatus
    assert SCENARIO_LIFECYCLE.status_type is ScenarioStatus


def test_terminal_statuses() -> None:
    assert FACT_LIFECYCLE.is_terminal(FactStatus.DISMISSED)
    assert FACT_LIFECYCLE.is_terminal(FactStatus.SUPERSEDED)
    assert not FACT_LIFECYCLE.is_terminal(FactStatus.CONFIRMED)
    assert DRAFT_LIFECYCLE.is_terminal(DraftStatus.ANSWERED)
    assert DRAFT_LIFECYCLE.is_terminal(DraftStatus.DISCARDED)
    assert DEADLINE_LIFECYCLE.is_terminal(DeadlineStatus.DONE)
    assert not DEADLINE_LIFECYCLE.is_terminal(DeadlineStatus.MISSED)


def test_status_of_another_lifecycle_is_rejected() -> None:
    with pytest.raises(TypeError):
        FACT_LIFECYCLE.can_transition(DraftStatus.DRAFTING, FactStatus.CONFIRMED)


def test_table_must_list_every_status() -> None:
    with pytest.raises(ValueError, match="missing"):
        Lifecycle("broken", ScenarioStatus, {ScenarioStatus.SAVED: frozenset()})


def test_table_targets_must_be_of_the_same_type() -> None:
    with pytest.raises(TypeError):
        Lifecycle(
            "broken",
            ScenarioStatus,
            {
                ScenarioStatus.SAVED: frozenset({DraftStatus.READY}),
                ScenarioStatus.CONFIRMED: frozenset(),
            },
        )


def test_invalid_transition_message_names_both_statuses() -> None:
    with pytest.raises(InvalidTransition, match="draft: answered -> drafting"):
        DRAFT_LIFECYCLE.transition(DraftStatus.ANSWERED, DraftStatus.DRAFTING)
