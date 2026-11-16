"""A chat turn's stored outcome (ADR-0023, ADR-0024, task 7.13).

An assistant message holds one of these, encrypted: the verified answer as shown claims, a
referral from the catalog alone, or a failure with its fixed code. Its tool calls are kept with
it: which tool, at which position in the turn, which case-file objects it returned, never the
model's arguments (they can echo case-file values).

A thread is answered by one agent (ADR-0033): the chat agent, or the What if assistant, whose
answers also hold the simulations and the AI estimates their calculation claims cite.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Final, Literal, Self
from uuid import UUID

from pydantic import Field, NonNegativeInt, StringConstraints, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    ClaimKind,
    ShownClaim,
)
from raindeer.domain.estimates import Estimate, Simulation
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import Identifier
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import Code

# A user's question.
ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
# Claims a chat answer holds at most, so a turn makes at most this many judge calls.
MAX_ANSWER_CLAIMS: Final = 6
# What a What if answer holds at most besides its claims (ADR-0033).
MAX_ANSWER_SIMULATIONS: Final = 2
MAX_ANSWER_ESTIMATES: Final = 3


class ChatAgent(StrEnum):
    """Which agent answers a thread; its first message fixes it (ADR-0033)."""

    CHAT = "chat"
    WHAT_IF = "what_if"


class ChatAnswerKind(StrEnum):
    ANSWER = "answer"
    # Out of scope: the referral alone, with no model-written claims.
    REFERRAL = "referral"


class ChatStatus(StrEnum):
    """What a running turn is doing, for the stream's status line."""

    THINKING = "thinking"
    SEARCHING = "searching"
    CHECKING = "checking"


class ChatErrorCode(StrEnum):
    """Why a turn ended without an answer; texts come from the i18n files."""

    AGENT_FAILED = "agent_failed"
    MODEL_UNAVAILABLE = "model_unavailable"
    BUDGET_EXCEEDED = "budget_exceeded"


class ChatAnswerContent(DomainModel):
    kind: ChatAnswerKind
    claims: Annotated[tuple[ShownClaim, ...], Field(max_length=MAX_ANSWER_CLAIMS)] = ()
    removed_claims: NonNegativeInt = 0
    # A code from docs/catalog/referrals.yaml; only on a referral.
    referral: Code | None = None
    # The object cards (ADR-0023, 2026-11-10): the objects the kept claims cite, then the
    # findings the tools returned (an agent's proposal), once each, without the object in view.
    objects: tuple[ObjectRef, ...] = ()
    # The day the cited sections were served on.
    as_of: date
    # A What if answer's results (ADR-0033): the simulations its kept claims cite and the
    # estimates that passed their checks. Empty in an answer stored before task 11.3.
    simulations: Annotated[tuple[Simulation, ...], Field(max_length=MAX_ANSWER_SIMULATIONS)] = ()
    estimates: Annotated[tuple[Estimate, ...], Field(max_length=MAX_ANSWER_ESTIMATES)] = ()

    @model_validator(mode="after")
    def _referral_alone(self) -> Self:
        is_referral = self.kind is ChatAnswerKind.REFERRAL
        if is_referral != (self.referral is not None):
            raise ValueError("a referral answer, and only one, names its referral")
        tool_results = self.objects or self.simulations or self.estimates
        if is_referral and (self.claims or self.removed_claims or tool_results):
            raise ValueError("a referral answer has no model-written claims and no tool results")
        return self

    @model_validator(mode="after")
    def _calculations_cite_held_results(self) -> Self:
        results = self.results()
        if len(results) != len(self.simulations) + len(self.estimates):
            raise ValueError("an answer's simulations and estimates have distinct ids")
        held_simulations = {s.id for s in self.simulations}
        if any(not e.simulation_ids() <= held_simulations for e in self.estimates):
            raise ValueError("an estimate reads only simulations its answer holds")
        estimates = {e.id for e in self.estimates}
        for shown in self.claims:
            cited = [c for c in shown.claim.citations if isinstance(c, CalculationCitation)]
            if any(results.get(c.result_id) is not c.result for c in cited):
                raise ValueError("a calculation claim cites a result its answer holds")
            cited_ids = {c.result_id for c in cited}
            if shown.claim.kind is ClaimKind.CALCULATION and any(
                slot.ref not in cited_ids for slot in shown.slots
            ):
                raise ValueError("a calculation claim's slots read only the results it cites")
            # A simulation's or an estimate's value is said only by a calculation claim on it.
            if shown.claim.kind is not ClaimKind.CALCULATION and any(
                slot.ref in results for slot in shown.slots
            ):
                raise ValueError("only a calculation claim shows a result's value")
            for slot in shown.slots:
                from_estimate = slot.ref is not None and slot.ref in estimates
                if from_estimate != (slot.provenance is ProvenanceKind.AI_ESTIMATE):
                    raise ValueError("a value from an estimate, and only one, is an ai_estimate")
        return self

    def results(self) -> dict[UUID, CalculationResult]:
        """The kind of each simulation and estimate the answer holds, by id."""
        results = {s.id: CalculationResult.SIMULATION for s in self.simulations}
        results.update((e.id, CalculationResult.ESTIMATE) for e in self.estimates)
        return results


class ChatFailure(DomainModel):
    kind: Literal["failed"] = "failed"
    error: ChatErrorCode


class ChatToolCall(DomainModel):
    # In the turn, from 1: the stream's `call-N`.
    position: Annotated[int, Field(ge=1, le=999)]
    name: Identifier
    objects: tuple[ObjectRef, ...] = ()
    # The refusal's fixed code (`not_found`, `invalid_arguments`, ...).
    error: Code | None = None
