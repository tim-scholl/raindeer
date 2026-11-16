"""Claims: the only form agent text takes on its way to a user (ADR-0024).

A claim is one sentence of parts: text runs the model wrote and value slots the system fills
from stored objects. Text runs hold no digit (AGENTS.md rule 1), so an amount, date or deadline
a model wrote can't be stored or shown. Every claim cites its support by kind: section versions
(`legal`), case-file objects (`case`), catalog entries (`catalog`), or a simulation or an AI
estimate held by the same What if answer (`calculation`, ADR-0033).
"""

from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, NonNegativeInt, StringConstraints, field_validator, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import FactValue

_DOTTED = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$"

# What a slot names, e.g. "decision.amount" or "deadline.due_date"; the names the system can
# resolve are listed with the resolver (task 7.11).
SlotName = Annotated[str, StringConstraints(pattern=_DOTTED, max_length=64)]
# A catalog entry a claim cites, e.g. "referral.legal_aid" or "draft.appeal.recipient".
CatalogEntry = Annotated[str, StringConstraints(pattern=_DOTTED, max_length=128)]


class ClaimKind(StrEnum):
    LEGAL = "legal"
    CASE = "case"
    CATALOG = "catalog"
    # A What if answer's sentence on one of its simulations or estimates (ADR-0033). Not in the
    # kinds the chat agent, explainer and drafter write (`agents.claims.ModelClaim`, R1).
    CALCULATION = "calculation"


class SlotUnit(StrEnum):
    """How the frontend formats an integer or money slot; dates and periods need none."""

    DAYS = "days"
    EUR_PER_MONTH = "eur_per_month"


class TextRun(DomainModel):
    type: Literal["text"] = "text"
    text: Annotated[str, StringConstraints(min_length=1, max_length=2000)]

    @field_validator("text")
    @classmethod
    def _no_digit(cls, text: str) -> str:
        # isnumeric covers every Unicode digit, superscripts and fractions, not only 0-9.
        if any(char.isnumeric() for char in text):
            raise ValueError("a text run may not contain a digit; values go in slots")
        return text


class ValueSlot(DomainModel):
    """A value the model names but never spells; resolved from a stored object."""

    type: Literal["slot"] = "slot"
    slot: SlotName
    # The object the value is read from, when the slot name alone doesn't say which.
    ref: UUID | None = None


ClaimPart = Annotated[TextRun | ValueSlot, Field(discriminator="type")]


class ResolvedSlot(DomainModel):
    """A slot with the stored value it names and where that value comes from."""

    type: Literal["slot"] = "slot"
    slot: SlotName
    ref: UUID | None = None
    value: FactValue
    unit: SlotUnit | None = None
    provenance: ProvenanceKind


class SectionCitation(DomainModel):
    type: Literal["section_version"] = "section_version"
    section_version_id: UUID
    # The stored `verified` citation, once the answer is stored (task 7.11); None before.
    citation_id: UUID | None = None


class ObjectCitation(DomainModel):
    type: Literal["object"] = "object"
    object: ObjectRef


class CatalogCitation(DomainModel):
    type: Literal["catalog"] = "catalog"
    entry: CatalogEntry


class CalculationResult(StrEnum):
    SIMULATION = "simulation"
    ESTIMATE = "estimate"


class CalculationCitation(DomainModel):
    """A simulation or an estimate of the same answer, by its id (`ChatAnswerContent` checks
    that the answer holds it)."""

    type: Literal["calculation"] = "calculation"
    result: CalculationResult
    result_id: UUID


CitationRef = Annotated[
    SectionCitation | ObjectCitation | CatalogCitation | CalculationCitation,
    Field(discriminator="type"),
]

_CITES: dict[ClaimKind, type[DomainModel]] = {
    ClaimKind.LEGAL: SectionCitation,
    ClaimKind.CASE: ObjectCitation,
    ClaimKind.CATALOG: CatalogCitation,
    ClaimKind.CALCULATION: CalculationCitation,
}


class Claim(DomainModel):
    kind: ClaimKind
    parts: Annotated[tuple[ClaimPart, ...], Field(min_length=1)]
    citations: Annotated[tuple[CitationRef, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _cites_its_kind(self) -> Self:
        expected = _CITES[self.kind]
        if any(not isinstance(citation, expected) for citation in self.citations):
            raise ValueError(f"a {self.kind.value} claim cites only {expected.__name__}")
        return self


class VerifiedText(DomainModel):
    """The claims the verifier passed, and how many it removed (the UI says some were)."""

    claims: tuple[Claim, ...]
    removed_claims: NonNegativeInt = 0


class ShownClaim(DomainModel):
    """A kept claim with the values its slots had when the verifier judged it (task 7.12): what
    is stored and shown, so a later change to an object can't put an unjudged value in it."""

    claim: Claim
    # One per value slot of the claim, in part order.
    slots: tuple[ResolvedSlot, ...] = ()

    @model_validator(mode="after")
    def _slots_match_the_parts(self) -> Self:
        named = [(p.slot, p.ref) for p in self.claim.parts if isinstance(p, ValueSlot)]
        if named != [(s.slot, s.ref) for s in self.slots]:
            raise ValueError("the resolved slots don't match the claim's value slots")
        return self
