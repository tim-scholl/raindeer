"""Finding kinds and their typed payloads (ADR-0011).

Titles and bodies of system findings are rendered from kind + payload through i18n; amounts and
dates in a payload come from engines. Adding a kind means a payload model here and strings in
all three i18n files.
"""

from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, Field, JsonValue, StringConstraints, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DeadlineAssumption, DocumentType
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import DatePeriod, Money


class FindingKind(StrEnum):
    NEW_DECISION = "new_decision"
    INCOME_MISMATCH = "income_mismatch"
    DEADLINE_FOUND = "deadline_found"
    POSSIBLE_ENTITLEMENT = "possible_entitlement"
    RULE_CHANGE = "rule_change"
    AGENT_PROPOSAL = "agent_proposal"
    DOCUMENT_REVIEW = "document_review"
    CALCULATION_DIFFERS = "calculation_differs"
    INCOME_LIMIT_AT_RISK = "income_limit_at_risk"


class Severity(StrEnum):
    """Calm urgency: the channel escalates, not the tone."""

    INFO = "info"
    ATTENTION = "attention"
    URGENT = "urgent"


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]


class NewDecisionPayload(DomainModel):
    kind: Literal[FindingKind.NEW_DECISION] = FindingKind.NEW_DECISION
    decision: ObjectRef
    benefit_code: BenefitCode
    amount_monthly: Money | None = None
    previous_amount_monthly: Money | None = None


class IncomeMismatchPayload(DomainModel):
    kind: Literal[FindingKind.INCOME_MISMATCH] = FindingKind.INCOME_MISMATCH
    period: DatePeriod
    expected: Money
    expected_source: ObjectRef
    observed: Money
    # The month's income facts that add up to `observed` (earned and other, task 3.13).
    observed_sources: Annotated[tuple[ObjectRef, ...], Field(min_length=1)]


class DeadlineFoundPayload(DomainModel):
    kind: Literal[FindingKind.DEADLINE_FOUND] = FindingKind.DEADLINE_FOUND
    deadline: ObjectRef
    # Snapshot at the time of the finding; the deadline itself holds the current date.
    due_date: date
    source_decision: ObjectRef | None = None
    # Empty for an exact date; otherwise the card says it is an estimate and why (ADR-0018).
    assumptions: tuple[DeadlineAssumption, ...] = ()

    @model_validator(mode="after")
    def _assumptions_once(self) -> Self:
        if len(set(self.assumptions)) != len(self.assumptions):
            raise ValueError("an assumption is listed more than once")
        return self


class PossibleEntitlementPayload(DomainModel):
    kind: Literal[FindingKind.POSSIBLE_ENTITLEMENT] = FindingKind.POSSIBLE_ENTITLEMENT
    benefit_code: BenefitCode
    estimated_monthly: Money | None = None
    rules_version: str


class RuleChangePayload(DomainModel):
    kind: Literal[FindingKind.RULE_CHANGE] = FindingKind.RULE_CHANGE
    rule_id: str
    rules_version: str
    effective_from: date
    affected: tuple[ObjectRef, ...] = ()


class AgentProposalPayload(DomainModel):
    """A command an agent proposed; `accept_finding` dispatches it as the user (ADR-0008)."""

    kind: Literal[FindingKind.AGENT_PROPOSAL] = FindingKind.AGENT_PROPOSAL
    agent: Identifier
    command: Identifier
    input: dict[str, JsonValue]


class DocumentReviewPayload(DomainModel):
    """Asks the user to check what was read from a document; counts only, no values (ADR-0016)."""

    kind: Literal[FindingKind.DOCUMENT_REVIEW] = FindingKind.DOCUMENT_REVIEW
    document: ObjectRef
    document_type: DocumentType
    # Proposed values to confirm, correct or dismiss.
    values_to_check: Annotated[int, Field(ge=0)]
    # Fields marked needs_review: the user is asked to fill them in.
    values_missing: Annotated[int, Field(ge=0)]


class CalculationDiffersPayload(DomainModel):
    """A decision whose amount doesn't follow from its own stated basis: the rules recompute the
    first month of its period (ADR-0028 "Reproduction check", D13, D20). A yleistuki decision
    states a daily amount, so both amounts are daily (`per_day`)."""

    kind: Literal[FindingKind.CALCULATION_DIFFERS] = FindingKind.CALCULATION_DIFFERS
    decision: ObjectRef
    benefit_code: BenefitCode
    decision_amount: Money
    calculated_amount: Money
    per_day: bool = False
    # The first day of the month recomputed.
    month: date
    rules_version: str

    @model_validator(mode="after")
    def _first_day(self) -> Self:
        if self.month.day != 1:
            raise ValueError("month is the first day of a month")
        return self


class StudyAidGiveUpAction(StrEnum):
    """A planned aid month is cancelled in advance; a paid one is returned by the return date
    (mirrors the study aid engine's own action, which `domain` can't import)."""

    CANCEL = "cancel"
    RETURN = "return"


class StudyAidGiveUpMonth(DomainModel):
    month: date
    aid: Money
    action: StudyAidGiveUpAction

    @model_validator(mode="after")
    def _first_day(self) -> Self:
        if self.month.day != 1:
            raise ValueError("month is the first day of a month")
        return self


class IncomeLimitAtRiskPayload(DomainModel):
    """The projected income of a calendar year is above the study grant's limit and the
    tolerance: what Kela would recover and the fewest months to cancel or return (ADR-0034,
    phase 12 D12). The amounts are the study aid engine's at the time of the finding; the
    Benefits card shows the live ones. The proposed deadline is the return date."""

    kind: Literal[FindingKind.INCOME_LIMIT_AT_RISK] = FindingKind.INCOME_LIMIT_AT_RISK
    year: int
    # The year's projected income counted (earned and other, less the aid) and the limit.
    counted_total: Money
    limit: Money
    excess: Money
    # The months Kela would recover (latest first) and their aid with the surcharge.
    recovered_months: tuple[date, ...]
    recovery_total: Money
    # The fewest months to give up, in the order to pick them.
    give_up: tuple[StudyAidGiveUpMonth, ...]
    # 30 April of the following year.
    return_by: date
    deadline: ObjectRef
    rules_version: str
    # The engine's: `estimated` while a month is estimated or a parameter assumed. A finding
    # stored before the field existed reads as an estimate, the cautious way.
    provenance: ProvenanceKind = ProvenanceKind.ESTIMATED

    @model_validator(mode="after")
    def _months(self) -> Self:
        if any(m.day != 1 for m in self.recovered_months):
            raise ValueError("a recovered month is the first day of a month")
        given = [m.month for m in self.give_up]
        if len(set(given)) != len(given):
            raise ValueError("a month is given up once")
        return self


_PAYLOAD_MODELS = (
    NewDecisionPayload
    | IncomeMismatchPayload
    | DeadlineFoundPayload
    | PossibleEntitlementPayload
    | RuleChangePayload
    | AgentProposalPayload
    | DocumentReviewPayload
    | CalculationDiffersPayload
    | IncomeLimitAtRiskPayload
)

FindingPayload = Annotated[_PAYLOAD_MODELS, Field(discriminator="kind")]


def _payload_types() -> dict[FindingKind, type[BaseModel]]:
    types: dict[FindingKind, type[BaseModel]] = {}
    for model in get_args(_PAYLOAD_MODELS):
        (kind,) = get_args(model.model_fields["kind"].annotation)
        types[kind] = model
    return types


FINDING_PAYLOAD_TYPES: MappingProxyType[FindingKind, type[BaseModel]] = MappingProxyType(
    _payload_types()
)
