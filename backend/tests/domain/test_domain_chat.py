"""A chat answer's simulations and estimates, and the thread's agent (ADR-0033, task 11.3): a
calculation claim cites a result its answer holds, a value from an estimate is an AI estimate, and
a chat thread holds neither."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from raindeer.domain.chat import ChatAgent, ChatAnswerContent, ChatAnswerKind
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    Claim,
    ClaimKind,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.estimates import (
    CatalogSimulation,
    Estimate,
    EstimateInput,
    EstimateMessageSource,
    EstimateSimulationSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    StepOperation,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole, ScenarioType
from raindeer.domain.models import ChatMessage, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import ChatMessageStatus, FactStatus
from raindeer.domain.values import Money, MoneyValue

AS_OF = date(2026, 10, 1)
NOW = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)


def _simulation() -> CatalogSimulation:
    return CatalogSimulation(
        id=new_id(),
        type=ScenarioType.TAKE_JOB,
        inputs={"gross_monthly_pay": {"cents": 160_000}},
        result={"type": "take_job"},
    )


def _estimate(simulation_id: UUID | None = None) -> Estimate:
    source = (
        EstimateMessageSource(message_id=new_id())
        if simulation_id is None
        else EstimateSimulationSource(simulation_id=simulation_id, slot="simulation.m6.total")
    )
    return Estimate(
        id=new_id(),
        subject=(TextRun(text="Ero vuoden ajalta"),),
        unit=EstimateUnit.EUR,
        amount=Money(cents=120_000),
        inputs=(
            EstimateInput(
                name="month", value=Decimal(100), unit=QuantityUnit.EUR_PER_MONTH, source=source
            ),
            EstimateInput(
                name="months",
                value=Decimal(12),
                unit=QuantityUnit.MONTHS,
                source=EstimateMessageSource(message_id=new_id()),
            ),
        ),
        steps=(
            EstimateStep(
                name="year",
                operation=StepOperation.MULTIPLY,
                operands=("month", "months"),
                result=Decimal(1200),
            ),
        ),
    )


def _slot(slot: str, ref: UUID, provenance: ProvenanceKind) -> ResolvedSlot:
    return ResolvedSlot(
        slot=slot,
        ref=ref,
        value=MoneyValue(value=Money(cents=120_000)),
        unit=SlotUnit.EUR_PER_MONTH,
        provenance=provenance,
    )


def _calculation(
    result: CalculationResult,
    result_id: UUID,
    *,
    slot: str = "estimate.value",
    ref: UUID | None = None,
    provenance: ProvenanceKind = ProvenanceKind.AI_ESTIMATE,
) -> ShownClaim:
    slot_ref = result_id if ref is None else ref
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CALCULATION,
            parts=(TextRun(text="Arvio on "), ValueSlot(slot=slot, ref=slot_ref)),
            citations=(CalculationCitation(result=result, result_id=result_id),),
        ),
        slots=(_slot(slot, slot_ref, provenance),),
    )


def _answer(**fields: Any) -> ChatAnswerContent:
    return ChatAnswerContent(kind=ChatAnswerKind.ANSWER, as_of=AS_OF, **fields)


def test_an_answer_stored_before_the_phase_still_parses() -> None:
    # As chat answers were stored by task 7.13: no simulations and no estimates.
    stored = {
        "kind": "answer",
        "claims": [],
        "removed_claims": 1,
        "referral": None,
        "objects": [],
        "as_of": "2026-09-01",
    }
    answer = ChatAnswerContent.model_validate(stored)
    assert (answer.simulations, answer.estimates) == ((), ())


def test_an_answer_holds_its_simulations_and_estimates_and_claims_on_them() -> None:
    simulation = _simulation()
    estimate = _estimate(simulation.id)
    answer = _answer(
        simulations=(simulation,),
        estimates=(estimate,),
        claims=(
            _calculation(
                CalculationResult.SIMULATION,
                simulation.id,
                slot="simulation.total_difference",
                provenance=ProvenanceKind.CALCULATED,
            ),
            _calculation(CalculationResult.ESTIMATE, estimate.id),
        ),
    )
    assert answer.simulations == (simulation,) and answer.estimates == (estimate,)


def test_at_most_two_simulations_and_three_estimates() -> None:
    with pytest.raises(ValidationError):
        _answer(simulations=tuple(_simulation() for _ in range(3)))
    with pytest.raises(ValidationError):
        _answer(estimates=tuple(_estimate() for _ in range(4)))


def test_a_calculation_claim_citing_a_result_the_answer_doesnt_hold_is_refused() -> None:
    simulation = _simulation()
    estimate = _estimate()
    with pytest.raises(ValidationError, match="holds"):
        _answer(claims=(_calculation(CalculationResult.ESTIMATE, new_id()),))
    # Cited as the other kind of result.
    with pytest.raises(ValidationError, match="holds"):
        _answer(
            simulations=(simulation,),
            claims=(_calculation(CalculationResult.ESTIMATE, simulation.id),),
        )
    with pytest.raises(ValidationError, match="holds"):
        _answer(
            estimates=(estimate,),
            claims=(
                _calculation(
                    CalculationResult.SIMULATION,
                    estimate.id,
                    slot="simulation.total_difference",
                    provenance=ProvenanceKind.CALCULATED,
                ),
            ),
        )


def test_a_calculation_claims_slots_read_only_the_results_it_cites() -> None:
    first, second = _estimate(), _estimate()
    with pytest.raises(ValidationError, match="cites"):
        _answer(
            estimates=(first, second),
            claims=(_calculation(CalculationResult.ESTIMATE, first.id, ref=second.id),),
        )


def test_a_value_from_an_estimate_is_an_ai_estimate_and_only_such_a_value_is() -> None:
    estimate = _estimate()
    with pytest.raises(ValidationError, match="ai_estimate"):
        _answer(
            estimates=(estimate,),
            claims=(
                _calculation(
                    CalculationResult.ESTIMATE, estimate.id, provenance=ProvenanceKind.CALCULATED
                ),
            ),
        )
    decision_id = new_id()
    legal = ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(ValueSlot(slot="decision.amount", ref=decision_id),),
            citations=(SectionCitation(section_version_id=new_id()),),
        ),
        slots=(_slot("decision.amount", decision_id, ProvenanceKind.AI_ESTIMATE),),
    )
    with pytest.raises(ValidationError, match="ai_estimate"):
        _answer(claims=(legal,))


def test_an_estimate_reads_only_simulations_of_its_answer() -> None:
    with pytest.raises(ValidationError, match="simulation"):
        _answer(estimates=(_estimate(new_id()),))


def test_results_have_distinct_ids() -> None:
    simulation = _simulation()
    with pytest.raises(ValidationError, match="distinct"):
        _answer(simulations=(simulation, simulation))


def test_a_referral_holds_no_simulation_or_estimate() -> None:
    with pytest.raises(ValidationError, match="referral"):
        ChatAnswerContent(
            kind=ChatAnswerKind.REFERRAL,
            referral="legal_aid",
            estimates=(_estimate(),),
            as_of=AS_OF,
        )


def test_only_a_calculation_claim_citing_a_result_shows_its_value() -> None:
    simulation, estimate = _simulation(), _estimate()
    for result_id, provenance in (
        (estimate.id, ProvenanceKind.AI_ESTIMATE),
        (simulation.id, ProvenanceKind.CALCULATED),
    ):
        legal = ShownClaim(
            claim=Claim(
                kind=ClaimKind.LEGAL,
                parts=(TextRun(text="Tuki on "), ValueSlot(slot="estimate.value", ref=result_id)),
                citations=(SectionCitation(section_version_id=new_id()),),
            ),
            slots=(_slot("estimate.value", result_id, provenance),),
        )
        with pytest.raises(ValidationError, match="calculation"):
            _answer(simulations=(simulation,), estimates=(estimate,), claims=(legal,))


# --- the thread's agent --------------------------------------------------------------------------


def _message(**overrides: Any) -> ChatMessage:
    fields: dict[str, Any] = {
        "id": new_id(),
        "user_id": new_id(),
        "origin_event_id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "thread_id": new_id(),
        "role": ChatRole.ASSISTANT,
        "content": _answer(estimates=(_estimate(),)),
        "status": ChatMessageStatus.COMPLETE,
        "agent": ChatAgent.WHAT_IF,
    }
    fields.update(overrides)
    return ChatMessage(**fields)


def test_a_message_is_a_chat_message_unless_it_says_otherwise() -> None:
    question = _message(role=ChatRole.USER, content="TEST kysymys", agent=ChatAgent.CHAT)
    stored = question.model_dump(mode="json")
    del stored["agent"]
    assert ChatMessage.model_validate(stored).agent is ChatAgent.CHAT


def test_only_a_what_if_answer_holds_simulations_and_estimates() -> None:
    assert _message().agent is ChatAgent.WHAT_IF
    with pytest.raises(ValidationError, match="what_if"):
        _message(agent=ChatAgent.CHAT)


def test_a_what_if_thread_has_no_context_object() -> None:
    with pytest.raises(ValidationError, match="context"):
        _message(context_object=ObjectRef(type=ObjectType.DECISION, id=new_id()))


def test_no_fact_is_an_ai_estimate() -> None:
    with pytest.raises(ValidationError, match="ai_estimate"):
        Fact(
            id=new_id(),
            user_id=new_id(),
            origin_event_id=new_id(),
            created_at=NOW,
            updated_at=NOW,
            key="housing.rent_monthly",
            value=MoneyValue(value=Money(cents=78_000)),
            status=FactStatus.PROPOSED,
            source_type=ProvenanceKind.AI_ESTIMATE,
        )
