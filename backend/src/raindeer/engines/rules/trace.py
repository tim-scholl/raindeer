"""Traces: how a benefit amount was calculated, inputs → rule → result (ADR-0028).

A trace is ordered steps. Each step has a code (an i18n key), its inputs (values with their
provenance and the case-file objects behind them), the parameters it used (value, period,
source), the rules it applies (a statute section, or an external source) and its result; the
trace lists the assumptions that applied. The engine writes it, no model does; it is stored
encrypted on the benefit and inside a scenario's results, as JSON (`to_json`).
"""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, PositiveInt, StringConstraints, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    ExternalParameterSource,
    ParameterSourceKind,
    SectionKey,
    StatuteId,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import (
    BooleanValue,
    CodeValue,
    DateValue,
    IntegerValue,
    Money,
    MoneyValue,
)
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import RuleParameter

# `housing_allowance.accepted_costs`: the benefit, then the step.
StepCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")]
InputName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$")]


class StatuteCitation(DomainModel):
    """A section of a statute in the corpus; the command resolves it to the section version in
    force for the month."""

    kind: Literal[ParameterSourceKind.CORPUS] = ParameterSourceKind.CORPUS
    statute_id: StatuteId
    section_key: SectionKey
    subsection: PositiveInt | None = None


# The rule a step applies: a corpus statute section, or an external source with its snapshot
# (an act outside the corpus, Kela's page).
RuleCitation = Annotated[StatuteCitation | ExternalParameterSource, Field(discriminator="kind")]


class RateValue(DomainModel):
    """A ratio (0.1825 for 18,25 %), e.g. a payslip's withholding rate."""

    type: Literal["rate"] = "rate"
    value: Decimal


TraceValue = Annotated[
    MoneyValue | IntegerValue | BooleanValue | DateValue | CodeValue | RateValue,
    Field(discriminator="type"),
]


class TraceInput(DomainModel):
    """A value a step reads: from the case file (its provenance and objects), or an earlier
    step's result (`calculated`)."""

    name: InputName
    value: TraceValue
    provenance: ProvenanceKind
    sources: tuple[ObjectRef, ...] = ()


class TraceStep(DomainModel):
    code: StepCode
    inputs: tuple[TraceInput, ...]
    parameters: tuple[RuleParameter, ...] = ()
    rules: Annotated[tuple[RuleCitation, ...], Field(min_length=1)]
    result: TraceValue


class ReasonCode(StrEnum):
    """Why the rules didn't compute an amount."""

    # Åland's municipalities: their rules are out of scope (D16).
    ALAND_MUNICIPALITY = "aland_municipality"
    # Not a municipality code of the reference tables.
    UNKNOWN_MUNICIPALITY = "unknown_municipality"
    # Before the rules' first month, e.g. toimeentulotuki before 1.3.2026 (the pre-reform § 9 and
    # § 11 of 1412/1997 aren't modelled).
    MONTH_BEFORE_SUPPORTED_PERIOD = "month_before_supported_period"
    # The case file lacks a fact the month needs (rent, municipality, household, income; task
    # 6.6).
    MISSING_FACT = "missing_fact"
    # No reviewed parameter for the month, e.g. before the first period (task 6.6).
    MISSING_PARAMETER = "missing_parameter"
    # A scenario's yleistuki for a person neither receiving it nor unemployed or working
    # part-time (ADR-0028; task 6.10): it doesn't apply, the amount shown is zero.
    YLEISTUKI_NOT_APPLICABLE = "yleistuki_not_applicable"


class Trace(DomainModel):
    benefit: BenefitCode
    month: date
    rules_version: str
    tables_version: str
    # Empty when the rules refused to compute (`reason`).
    steps: tuple[TraceStep, ...]
    # Sorted, each once.
    assumptions: tuple[Assumption, ...] = ()
    reason: ReasonCode | None = None

    @model_validator(mode="after")
    def _assumptions_sorted(self) -> Self:
        if list(self.assumptions) != sorted(set(self.assumptions)):
            raise ValueError("assumptions are sorted, each once")
        return self

    def step(self, code: str) -> TraceStep:
        """The step `code`; KeyError if the trace has none."""
        for step in self.steps:
            if step.code == code:
                return step
        raise KeyError(code)

    def to_json(self) -> dict[str, JsonValue]:
        """The trace as stored (encrypted) on a benefit and served by the API."""
        return self.model_dump(mode="json")


class Result(DomainModel):
    """A benefit's amount for a month with its trace, or the reason there is none.

    `provenance` is `calculated`, or `estimated` when a parameter was assumed unchanged (D15).
    An amount of zero is a result (e.g. below the minimum payable), not a refusal."""

    benefit: BenefitCode
    month: date
    amount: Money | None
    reason: ReasonCode | None = None
    provenance: ProvenanceKind
    trace: Trace

    @model_validator(mode="after")
    def _amount_or_reason(self) -> Self:
        if (self.amount is None) == (self.reason is None):
            raise ValueError("a result has an amount or a reason, not both")
        if self.trace.reason is not self.reason:
            raise ValueError("the trace's reason is the result's")
        if self.trace.benefit is not self.benefit or self.trace.month != self.month:
            raise ValueError("the trace is of the result's benefit and month")
        return self
