"""Object models: one per concept object, shared fields, statuses from the plan, invariants."""

from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

import pytest
from pydantic import ValidationError

from raindeer.domain import models
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import CaseObject
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    AgentProposalPayload,
    DeadlineFoundPayload,
    FindingKind,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import (
    BenefitStatus,
    DeadlineStatus,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ScenarioStatus,
    UserStatus,
)
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue

NOW = datetime(2026, 9, 29, 10, 0, tzinfo=UTC)

CONCEPT_OBJECTS = [
    "User",
    "Document",
    "Extraction",
    "Fact",
    "Decision",
    "Benefit",
    "Deadline",
    "Obligation",
    "Finding",
    "Scenario",
    "Draft",
    "Citation",
    "Event",
    "Notification",
    "ChatMessage",
]

# Statuses named in docs/implementation-plan.md (Data model v1) and, for benefits, the concept.
PLAN_STATUSES: dict[type[StrEnum], set[str]] = {
    DocumentStatus: {"received", "parsing", "extracted", "reviewed", "failed"},
    FactStatus: {"proposed", "confirmed", "dismissed", "superseded"},
    DeadlineStatus: {"proposed", "tracked", "dismissed", "done", "missed"},
    FindingStatus: {"new", "accepted", "dismissed"},
    ScenarioStatus: {"saved", "confirmed"},
    DraftStatus: {"drafting", "ready", "submitted", "awaiting", "answered"},
    BenefitStatus: {"paid", "changed", "maybe_eligible", "ended", "not_relevant"},
}


def shared(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": new_id(),
        "user_id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "origin_event_id": new_id(),
    }
    fields.update(overrides)
    return fields


def make_fact(**overrides: Any) -> models.Fact:
    fields = shared(
        key="housing.rent_monthly",
        value=MoneyValue(value=Money(cents=78_000)),
        status=FactStatus.PROPOSED,
        source_type=ProvenanceKind.DOCUMENT,
        source_id=new_id(),
    )
    fields.update(overrides)
    return models.Fact(**fields)


def test_every_concept_object_has_a_model() -> None:
    for name in CONCEPT_OBJECTS:
        assert hasattr(models, name), name


def test_object_types_cover_every_model() -> None:
    assert {t.value for t in ObjectType} == {
        "user",
        "document",
        "extraction",
        "fact",
        "decision",
        "benefit",
        "deadline",
        "obligation",
        "finding",
        "scenario",
        "draft",
        "citation",
        "event",
        "notification",
        "chat_message",
    }


@pytest.mark.parametrize(
    ("enum", "expected"), PLAN_STATUSES.items(), ids=lambda v: getattr(v, "__name__", "")
)
def test_plan_statuses_are_in_enums(enum: type[StrEnum], expected: set[str]) -> None:
    assert {s.value for s in enum} == expected


@pytest.mark.parametrize("name", [n for n in CONCEPT_OBJECTS if n not in {"User", "Event"}])
def test_case_objects_have_the_shared_fields(name: str) -> None:
    model = getattr(models, name)
    assert issubclass(model, CaseObject)
    for field in ("id", "user_id", "status", "created_at", "updated_at", "origin_event_id"):
        assert field in model.model_fields, (name, field)
    status_type = model.model_fields["status"].annotation
    assert isinstance(status_type, type) and issubclass(status_type, StrEnum), name


def test_user_and_event_shapes() -> None:
    assert "user_id" not in models.User.model_fields
    assert "status" in models.User.model_fields
    for field in ("status", "updated_at", "origin_event_id"):
        assert field not in models.Event.model_fields


def test_models_are_frozen_and_reject_extra_fields() -> None:
    fact = make_fact()
    with pytest.raises(ValidationError):
        fact.status = FactStatus.CONFIRMED
    with pytest.raises(ValidationError, match="extra"):
        make_fact(unexpected=1)
    assert fact.evolve(status=FactStatus.CONFIRMED).status is FactStatus.CONFIRMED


def test_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError):
        make_fact(created_at=datetime(2026, 9, 29, 10, 0))


def test_updated_at_not_before_created_at() -> None:
    with pytest.raises(ValidationError, match="updated_at"):
        make_fact(updated_at=NOW - timedelta(seconds=1))


def test_fact_value_must_match_the_registry() -> None:
    with pytest.raises(ValidationError, match="expects money"):
        make_fact(value=IntegerValue(value=780))
    with pytest.raises(ValidationError, match="unknown fact key"):
        make_fact(key="housing.moat_depth", value=IntegerValue(value=1))


def test_fact_validity_period() -> None:
    fact = make_fact(valid_from=date(2026, 5, 1), valid_to=date(2026, 12, 31))
    assert fact.valid_to == date(2026, 12, 31)
    with pytest.raises(ValidationError, match="valid_to"):
        make_fact(valid_from=date(2026, 5, 1), valid_to=date(2026, 4, 30))


def test_document_facts_need_a_source() -> None:
    with pytest.raises(ValidationError, match="source_id"):
        make_fact(source_type=ProvenanceKind.DOCUMENT, source_id=None)
    user_fact = make_fact(
        key="housing.type",
        value=CodeValue(value="rental"),
        source_type=ProvenanceKind.USER,
        source_id=None,
        status=FactStatus.CONFIRMED,
    )
    assert user_fact.source_type is ProvenanceKind.USER


def test_fact_can_point_to_the_fact_it_replaced() -> None:
    assert make_fact().supersedes_id is None
    earlier = new_id()
    assert make_fact(supersedes_id=earlier).supersedes_id == earlier
    own_id = new_id()
    with pytest.raises(ValidationError, match="supersede itself"):
        make_fact(id=own_id, supersedes_id=own_id)


def test_finding_payload_kind_must_match() -> None:
    deadline = ObjectRef(type=ObjectType.DEADLINE, id=new_id())
    payload = DeadlineFoundPayload(deadline=deadline, due_date=date(2026, 10, 23))
    finding = models.Finding(
        **shared(
            kind=FindingKind.DEADLINE_FOUND,
            severity=Severity.ATTENTION,
            payload=payload,
            status=FindingStatus.NEW,
        )
    )
    assert finding.title is None and finding.body is None
    with pytest.raises(ValidationError, match="payload"):
        models.Finding(
            **shared(
                kind=FindingKind.AGENT_PROPOSAL,
                severity=Severity.INFO,
                payload=payload,
                status=FindingStatus.NEW,
            )
        )


def test_agent_proposal_finding() -> None:
    finding = models.Finding(
        **shared(
            kind=FindingKind.AGENT_PROPOSAL,
            severity=Severity.INFO,
            payload=AgentProposalPayload(
                agent="caseworker", command="track_deadline", input={"deadline_id": str(new_id())}
            ),
            status=FindingStatus.NEW,
        )
    )
    assert finding.payload.kind is FindingKind.AGENT_PROPOSAL


def test_draft_types_v1() -> None:
    assert len(DraftType) == 6
    draft = models.Draft(
        **shared(type=DraftType.RECONSIDERATION_REQUEST, status=DraftStatus.DRAFTING)
    )
    assert draft.fields == {}


@pytest.mark.parametrize("status", list(DraftStatus))
def test_draft_submitted_at_matches_status(status: DraftStatus) -> None:
    base = shared(type=DraftType.CHANGE_REPORT, status=status)
    needs_timestamp = status in {DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED}
    models.Draft(**base, submitted_at=NOW if needs_timestamp else None)
    with pytest.raises(ValidationError, match="submitted_at"):
        models.Draft(**base, submitted_at=None if needs_timestamp else NOW)


def test_user_tombstone_invariants() -> None:
    active = models.User(
        id=new_id(),
        keycloak_sub="f3c1-test",
        locale="fi",
        plain_language=False,
        status=UserStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
        origin_event_id=new_id(),
    )
    assert active.deleted_at is None
    tombstone = active.evolve(
        status=UserStatus.DELETED,
        keycloak_sub=None,
        locale=None,
        plain_language=None,
        deleted_at=NOW,
        origin_event_id=None,
    )
    assert models.User.model_validate(tombstone.model_dump()) == tombstone
    with pytest.raises(ValidationError, match="deleted"):
        active.evolve(status=UserStatus.DELETED)
    with pytest.raises(ValidationError, match="deleted"):
        active.evolve(deleted_at=NOW)
    # ADR-0009: the tombstone clears preferences too.
    with pytest.raises(ValidationError, match="preferences"):
        active.evolve(status=UserStatus.DELETED, keycloak_sub=None, deleted_at=NOW)
    with pytest.raises(ValidationError, match="preferences"):
        active.evolve(locale=None)


def test_evolve_revalidates_invariants() -> None:
    draft = models.Draft(**shared(type=DraftType.CHANGE_REPORT, status=DraftStatus.READY))
    submitted = draft.evolve(status=DraftStatus.SUBMITTED, submitted_at=NOW)
    assert submitted.status is DraftStatus.SUBMITTED
    assert draft.status is DraftStatus.READY
    with pytest.raises(ValidationError, match="submitted_at"):
        draft.evolve(status=DraftStatus.SUBMITTED)
    with pytest.raises(ValidationError, match="updated_at"):
        draft.evolve(updated_at=NOW - timedelta(days=1))
    with pytest.raises(ValidationError, match="extra"):
        draft.evolve(unexpected=1)


def test_event_actor_and_tombstone_hash() -> None:
    event = models.Event(
        id=new_id(),
        user_id=new_id(),
        command="delete_account",
        actor_kind=ActorKind.USER,
        actor_id="user",
        idempotency_key=None,
        payload_hash=None,
        correlation_id=new_id(),
        created_at=NOW,
    )
    assert event.result == ()
    with pytest.raises(ValidationError):
        models.Event.model_validate({**event.model_dump(), "payload_hash": b"short"})


def test_event_with_hmac_round_trips_through_json() -> None:
    # Arbitrary bytes, not valid UTF-8: the HMAC must be written as base64.
    digest = bytes(range(224, 256))
    event = models.Event(
        id=new_id(),
        user_id=new_id(),
        command="confirm_fact",
        actor_kind=ActorKind.USER,
        actor_id=str(new_id()),
        idempotency_key=new_id(),
        payload_hash=digest,
        correlation_id=new_id(),
        result=(ResultRef(type=ObjectType.FACT, id=new_id(), status="confirmed"),),
        created_at=NOW,
    )
    assert models.Event.model_validate_json(event.model_dump_json()) == event


def test_notification_sent_at_matches_status() -> None:
    base = shared(
        object_ref=ObjectRef(type=ObjectType.DEADLINE, id=new_id()),
        channel="in_app",
        send_at=NOW,
    )
    models.Notification(**base, status=NotificationStatus.SCHEDULED)
    models.Notification(**base, status=NotificationStatus.SENT, sent_at=NOW)
    with pytest.raises(ValidationError, match="sent_at"):
        models.Notification(**base, status=NotificationStatus.SENT)
    with pytest.raises(ValidationError, match="sent_at"):
        models.Notification(**base, status=NotificationStatus.SCHEDULED, sent_at=NOW)


def test_extraction_model_alias_is_a_role_alias() -> None:
    base = shared(
        document_id=new_id(),
        schema_type="kela_decision",
        schema_version="1",
        payload={},
        prompt_version="extract-kela-decision@1",
        status="recorded",
    )
    models.Extraction(**base, model_alias="raindeer-extract")
    with pytest.raises(ValidationError):
        models.Extraction(**base, model_alias="gpt-5")
