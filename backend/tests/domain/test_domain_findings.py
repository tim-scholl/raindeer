"""Finding kinds with one typed payload each (ADR-0011), including agent proposals (ADR-0008)."""

from datetime import date
from typing import get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.findings import (
    FINDING_PAYLOAD_TYPES,
    AgentProposalPayload,
    CalculationDiffersPayload,
    DeadlineFoundPayload,
    DocumentReviewPayload,
    FindingKind,
    FindingPayload,
    IncomeLimitAtRiskPayload,
    IncomeMismatchPayload,
    Severity,
    StudyAidGiveUpAction,
    StudyAidGiveUpMonth,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DeadlineAssumption, DocumentType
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
        # Phase 6 (ADR-0028, D20).
        "calculation_differs",
        # Phase 12 (ADR-0034).
        "income_limit_at_risk",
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
    # A payload stored before ADR-0018 has no assumptions: an exact date.
    assert parsed.assumptions == ()


def test_assumption_names_from_adr_0018() -> None:
    assert {a.value for a in DeadlineAssumption} == {
        "sent_date_from_decision_date",
        "shortest_delivery",
        "letter_period_differs",
        "letter_period_only",
    }


def test_deadline_found_lists_its_assumptions_once() -> None:
    fields = {
        "deadline": ObjectRef(type=ObjectType.DEADLINE, id=new_id()),
        "due_date": date(2026, 11, 16),
        "source_decision": ObjectRef(type=ObjectType.DECISION, id=new_id()),
    }
    payload = DeadlineFoundPayload(
        **fields,
        assumptions=(
            DeadlineAssumption.SENT_DATE_FROM_DECISION_DATE,
            DeadlineAssumption.SHORTEST_DELIVERY,
        ),
    )
    assert PAYLOAD.validate_json(PAYLOAD.dump_json(payload)) == payload
    with pytest.raises(ValidationError, match="more than once"):
        DeadlineFoundPayload(
            **fields,
            assumptions=(
                DeadlineAssumption.SHORTEST_DELIVERY,
                DeadlineAssumption.SHORTEST_DELIVERY,
            ),
        )
    with pytest.raises(ValidationError):
        DeadlineFoundPayload(**fields, assumptions=("guessed",))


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


def test_calculation_differs_holds_both_amounts_of_one_month() -> None:
    fields = {
        "decision": ObjectRef(type=ObjectType.DECISION, id=new_id()),
        "benefit_code": BenefitCode.HOUSING_ALLOWANCE,
        "decision_amount": Money(cents=41_200),
        "calculated_amount": Money(cents=0),
        "rules_version": "2026-11-10",
    }
    payload = CalculationDiffersPayload(**fields, month=date(2026, 9, 1))
    assert payload.kind is FindingKind.CALCULATION_DIFFERS
    # A housing allowance decision states a monthly amount.
    assert payload.per_day is False
    assert PAYLOAD.validate_json(PAYLOAD.dump_json(payload)) == payload
    with pytest.raises(ValidationError, match="first day"):
        CalculationDiffersPayload(**fields, month=date(2026, 9, 15))


def _at_risk(**changes: object) -> IncomeLimitAtRiskPayload:
    fields: dict[str, object] = {
        "year": 2026,
        "counted_total": Money(cents=2_740_000),
        "limit": Money(cents=2_236_400),
        "excess": Money(cents=503_600),
        "recovered_months": (date(2026, 12, 1), date(2026, 11, 1), date(2026, 10, 1)),
        "recovery_total": Money(cents=185_560),
        "give_up": (
            StudyAidGiveUpMonth(
                month=date(2026, 12, 1), aid=Money(cents=57_538), action=StudyAidGiveUpAction.CANCEL
            ),
            StudyAidGiveUpMonth(
                month=date(2026, 10, 1), aid=Money(cents=57_538), action=StudyAidGiveUpAction.RETURN
            ),
        ),
        "return_by": date(2027, 4, 30),
        "deadline": ObjectRef(type=ObjectType.DEADLINE, id=new_id()),
        "rules_version": "2026-11-21",
    }
    return IncomeLimitAtRiskPayload.model_validate({**fields, **changes})


def test_income_limit_at_risk_round_trips_through_the_union() -> None:
    payload = _at_risk()
    parsed = PAYLOAD.validate_json(PAYLOAD.dump_json(payload))
    assert parsed == payload
    assert parsed.kind is FindingKind.INCOME_LIMIT_AT_RISK


def test_income_limit_at_risk_months_are_first_days_and_given_up_once() -> None:
    with pytest.raises(ValidationError, match="first day"):
        _at_risk(recovered_months=(date(2026, 12, 15),))
    month = StudyAidGiveUpMonth(
        month=date(2026, 12, 1), aid=Money(cents=1), action=StudyAidGiveUpAction.CANCEL
    )
    with pytest.raises(ValidationError, match="once"):
        _at_risk(give_up=(month, month))
    with pytest.raises(ValidationError, match="first day"):
        StudyAidGiveUpMonth(
            month=date(2026, 12, 2), aid=Money(cents=1), action=StudyAidGiveUpAction.RETURN
        )
