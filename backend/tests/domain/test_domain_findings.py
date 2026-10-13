"""Finding kinds with one typed payload each (ADR-0011), including agent proposals (ADR-0008)."""

from datetime import date
from typing import get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.findings import (
    FINDING_PAYLOAD_TYPES,
    AgentProposalPayload,
    DeadlineFoundPayload,
    DocumentReviewPayload,
    FindingKind,
    FindingPayload,
    IncomeMismatchPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import DatePeriod, Money

PAYLOAD = TypeAdapter[FindingPayload](FindingPayload)


def test_every_kind_has_exactly_one_payload_model() -> None:
    assert set(FINDING_PAYLOAD_TYPES) == set(FindingKind)
    models = list(FINDING_PAYLOAD_TYPES.values())
    assert len(models) == len(set(models))
    for kind, model in FINDING_PAYLOAD_TYPES.items():
        assert get_args(model.model_fields["kind"].annotation) == (kind,)


def test_kinds_named_in_the_concept() -> None:
    assert {k.value for k in FindingKind} == {
        "new_decision",
        "income_mismatch",
        "deadline_found",
        "possible_entitlement",
        "rule_change",
        "agent_proposal",
        "document_review",
    }


def test_severity_levels() -> None:
    assert [s.value for s in Severity] == ["info", "attention", "urgent"]


def test_payload_union_dispatches_on_kind() -> None:
    deadline_id = new_id()
    parsed = PAYLOAD.validate_python(
        {
            "kind": "deadline_found",
            "deadline": {"type": "deadline", "id": str(deadline_id)},
            "due_date": "2026-10-23",
        }
    )
    assert isinstance(parsed, DeadlineFoundPayload)
    assert parsed.due_date == date(2026, 10, 23)
    assert parsed.deadline == ObjectRef(type=ObjectType.DEADLINE, id=deadline_id)


def test_agent_proposal_holds_the_follow_up_command() -> None:
    fact_id = new_id()
    payload = AgentProposalPayload(
        agent="caseworker",
        command="confirm_fact",
        input={"fact_id": str(fact_id)},
    )
    round_tripped = PAYLOAD.validate_json(PAYLOAD.dump_json(payload))
    assert round_tripped == payload


@pytest.mark.parametrize("command", ["Confirm-Fact", "", "confirm fact", "1confirm"])
def test_agent_proposal_command_must_be_a_command_name(command: str) -> None:
    with pytest.raises(ValidationError):
        AgentProposalPayload(agent="caseworker", command=command, input={})


def test_payload_rejects_fields_of_another_kind() -> None:
    with pytest.raises(ValidationError):
        PAYLOAD.validate_python(
            {
                "kind": "agent_proposal",
                "agent": "a",
                "command": "track_deadline",
                "input": {},
                "due_date": "2026-10-23",
            }
        )


def test_document_review_counts_values_without_holding_them() -> None:
    document = ObjectRef(type=ObjectType.DOCUMENT, id=new_id())
    payload = DocumentReviewPayload(
        document=document,
        document_type=DocumentType.PAYSLIP,
        values_to_check=5,
        values_missing=1,
    )
    assert PAYLOAD.validate_json(PAYLOAD.dump_json(payload)) == payload
    with pytest.raises(ValidationError):
        DocumentReviewPayload(
            document=document,
            document_type=DocumentType.PAYSLIP,
            values_to_check=-1,
            values_missing=0,
        )


def test_income_mismatch_names_every_fact_it_adds_up() -> None:
    def fact() -> ObjectRef:
        return ObjectRef(type=ObjectType.FACT, id=new_id())

    fields = {
        "period": DatePeriod(start=date(2026, 9, 1), end=date(2026, 9, 30)),
        "expected": Money(cents=165_000),
        "expected_source": ObjectRef(type=ObjectType.DECISION, id=new_id()),
        "observed": Money(cents=141_010),
    }
    payload = IncomeMismatchPayload(**fields, observed_sources=(fact(), fact()))
    assert PAYLOAD.validate_json(PAYLOAD.dump_json(payload)) == payload
    with pytest.raises(ValidationError):
        IncomeMismatchPayload(**fields, observed_sources=())
