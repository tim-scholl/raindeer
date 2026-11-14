"""Claims as a model writes them, and the code checks every claim passes before the verifier sees
it (ADR-0024, task 7.11). Pure: the run's evidence and the slot sources come in as data.

A model writes `ModelClaim`s: text runs, value slots and what the claim cites, by the run's
handles (`ref-N`) or, for a catalog claim, by catalog entry. The checks turn each into a domain
`Claim` with ids, or refuse it with one fixed reason:
- a text run holds a digit (any Unicode digit): values go in slots;
- a cite or a slot's ref is a handle no tool gave out, or not a handle;
- a `legal` claim cites a section version no corpus tool returned in the run, or one not served
  on the run's `as_of` (not in force that day, or repealed);
- a `case` claim cites an object no tool returned, or a slot reads one;
- a `catalog` claim cites an entry the caller didn't offer;
- a slot doesn't resolve: an unknown name, the wrong object, no stored value.

A refused claim is removed; the answer counts it with the ones the verifier removes.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.agents.handles import HANDLE, Handles
from raindeer.agents.tools import ToolOutput, ToolText
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import (
    CatalogCitation,
    CitationRef,
    Claim,
    ClaimPart,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.claims import ClaimKind as DomainClaimKind
from raindeer.domain.corpus import Language
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import DecisionField
from raindeer.domain.models import Deadline, Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus
from raindeer.domain.values import (
    DateValue,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.queries._items import decision_provenance

# --- what the model writes ---------------------------------------------------------------------


class _Written(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ClaimKind(StrEnum):
    # The kinds the chat agent, the explainer and the drafter write: the domain's kinds before
    # ADR-0033 added `calculation`. Their output schemas carry this enum under this name, with
    # no description, and a recorded request is matched by its body (ADR-0013), so neither the
    # name, the members nor the missing docstring may change (phase 11's R1).
    LEGAL = "legal"
    CASE = "case"
    CATALOG = "catalog"


class ModelText(_Written):
    type: Literal["text"]
    # Digits are refused by the checks, per claim, not by this schema: one claim with a digit
    # must not fail the whole answer's validation.
    text: str = Field(min_length=1, max_length=2000)


class ModelSlot(_Written):
    type: Literal["slot"]
    slot: str = Field(min_length=1, max_length=64)
    # The handle of the object the value is read from; none for the decision in view.
    ref: str | None = None


ModelPart = Annotated[ModelText | ModelSlot, Field(discriminator="type")]


class ModelClaim(_Written):
    """One sentence as the model writes it; the agents' output schemas embed a list of these."""

    kind: ClaimKind
    parts: list[ModelPart] = Field(min_length=1, max_length=40)
    # Handles of section versions (`legal`) or objects (`case`), or catalog entries (`catalog`).
    cites: list[str] = Field(min_length=1, max_length=8)


class ClaimRefusal(StrEnum):
    DIGIT = "digit"
    UNKNOWN_REFERENCE = "unknown_reference"
    SECTION_NOT_RETRIEVED = "section_not_retrieved"
    SECTION_NOT_SERVED = "section_not_served"
    OBJECT_NOT_RETURNED = "object_not_returned"
    CATALOG_UNKNOWN = "catalog_unknown"
    UNRESOLVED_SLOT = "unresolved_slot"


# --- what the run returned ---------------------------------------------------------------------


@dataclass
class RunEvidence:
    """What a run's tools returned: the passages by section version and, for each object, every
    distinct output that returned it (redacted or public, as the model read it): a summary in a
    list and the object's own detail are both what the model knew. The caller adds the objects it
    put in the first messages itself."""

    as_of: date
    # The corpus wording the run reads (the tools' `language`).
    language: Language
    passages: dict[UUID, Passage] = field(default_factory=dict)
    objects: dict[ObjectRef, tuple[ToolText, ...]] = field(default_factory=dict, repr=False)

    def add(self, output: ToolOutput) -> None:
        for found in output.passages:
            self.passages.setdefault(found.section_version_id, found)
        for ref in output.objects:
            self.add_object(ref, output.text)

    def add_object(self, ref: ObjectRef, text: ToolText) -> None:
        seen = self.objects.get(ref, ())
        if text not in seen:
            self.objects[ref] = (*seen, text)

    def object_ref(self, id: UUID) -> ObjectRef | None:
        return next((ref for ref in self.objects if ref.id == id), None)


@dataclass(frozen=True)
class SlotSources:
    """The stored objects slots read from, by id, as loaded for the run's returned objects."""

    decisions: Mapping[UUID, Decision]
    deadlines: Mapping[UUID, Deadline]
    # The decision a decision slot without a ref reads: the one explained or in view.
    subject: UUID | None = None


# --- slots -------------------------------------------------------------------------------------

type _Read = tuple[FactValue, SlotUnit | None, ProvenanceKind]


@dataclass(frozen=True)
class SlotReader:
    source: ObjectType
    read: Callable[[Decision | Deadline], _Read | None]


def _decision_value(
    field_: DecisionField,
    value: Callable[[Decision], FactValue | None],
    unit: SlotUnit | None = None,
) -> SlotReader:
    def read(obj: Decision | Deadline) -> _Read | None:
        if not isinstance(obj, Decision) or obj.status is DecisionStatus.DISMISSED:
            return None
        found = value(obj)
        if found is None:
            return None
        return found, unit, decision_provenance(obj, field_)

    return SlotReader(ObjectType.DECISION, read)


def _due_date(obj: Decision | Deadline) -> _Read | None:
    if not isinstance(obj, Deadline) or obj.status is DeadlineStatus.DISMISSED:
        return None
    # The deadline engine's date, as the views badge it.
    return DateValue(value=obj.due_date), None, ProvenanceKind.CALCULATED


def _money(value: Money | None) -> MoneyValue | None:
    return None if value is None else MoneyValue(value=value)


def _day(value: date | None) -> DateValue | None:
    return None if value is None else DateValue(value=value)


# Every slot an agent may name; a test holds it to the agent eval's SLOT_NAMES (task 7.8).
# `decision.amount` is the letter's amount for its period, so it carries no unit (owner,
# 2026-11-04, task 7.11).
SLOT_READERS: Final[Mapping[str, SlotReader]] = MappingProxyType(
    {
        "decision.amount": _decision_value(DecisionField.AMOUNT, lambda d: _money(d.amount)),
        "decision.period": _decision_value(
            DecisionField.PERIOD,
            lambda d: None if d.period is None else PeriodValue(value=d.period),
        ),
        "decision.income_basis_monthly": _decision_value(
            DecisionField.INCOME_BASIS_MONTHLY,
            lambda d: _money(d.income_basis_monthly),
            SlotUnit.EUR_PER_MONTH,
        ),
        "decision.decision_date": _decision_value(
            DecisionField.DECISION_DATE, lambda d: _day(d.decision_date)
        ),
        "decision.sent_date": _decision_value(DecisionField.SENT_DATE, lambda d: _day(d.sent_date)),
        "decision.appeal.period_days": _decision_value(
            DecisionField.APPEAL,
            lambda d: None if d.appeal is None else IntegerValue(value=d.appeal.period_days),
            SlotUnit.DAYS,
        ),
        "deadline.due_date": SlotReader(ObjectType.DEADLINE, _due_date),
    }
)


def resolve_slot(slot: ValueSlot, sources: SlotSources) -> ResolvedSlot | None:
    """The stored value `slot` names, with its unit and provenance; None when it has none. A
    decision slot without a ref reads the subject decision."""
    reader = SLOT_READERS.get(slot.slot)
    if reader is None:
        return None
    ref = slot.ref
    if ref is None and reader.source is ObjectType.DECISION:
        ref = sources.subject
    if ref is None:
        return None
    objects = sources.decisions if reader.source is ObjectType.DECISION else sources.deadlines
    obj = objects.get(ref)
    read = None if obj is None else reader.read(obj)
    if read is None:
        return None
    value, unit, provenance = read
    return ResolvedSlot(slot=slot.slot, ref=ref, value=value, unit=unit, provenance=provenance)


# --- the checks --------------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckedClaim:
    """A claim that passed the code checks, with its slots resolved in part order."""

    claim: Claim
    slots: tuple[ResolvedSlot, ...]


class _Refused(Exception):
    def __init__(self, reason: ClaimRefusal) -> None:
        super().__init__(reason.value)
        self.reason = reason


def check_claim(
    written: ModelClaim,
    evidence: RunEvidence,
    handles: Handles,
    sources: SlotSources,
    *,
    catalog: Collection[str] = frozenset(),
) -> CheckedClaim | ClaimRefusal:
    """`written` as a domain claim with ids and resolved slots, or the first check it fails.
    `catalog` holds the entries a catalog claim may cite in this run."""
    try:
        citations = _citations(written, evidence, handles, catalog)
        parts, slots = _parts(written, evidence, handles, sources)
    except _Refused as refused:
        return refused.reason
    kind = DomainClaimKind(written.kind.value)
    return CheckedClaim(Claim(kind=kind, parts=parts, citations=citations), slots)


def _resolve(handle: str, handles: Handles) -> UUID:
    found = handles.resolve(handle) if HANDLE.fullmatch(handle) else None
    if found is None:
        raise _Refused(ClaimRefusal.UNKNOWN_REFERENCE)
    return found


def _citations(
    written: ModelClaim, evidence: RunEvidence, handles: Handles, catalog: Collection[str]
) -> tuple[CitationRef, ...]:
    citations: list[CitationRef] = []
    for cite in dict.fromkeys(written.cites):
        citations.append(_citation(written.kind, cite, evidence, handles, catalog))
    return tuple(citations)


def _citation(
    kind: ClaimKind, cite: str, evidence: RunEvidence, handles: Handles, catalog: Collection[str]
) -> CitationRef:
    if kind is ClaimKind.CATALOG:
        if cite not in catalog:
            raise _Refused(ClaimRefusal.CATALOG_UNKNOWN)
        return CatalogCitation(entry=cite)
    id = _resolve(cite, handles)
    if kind is ClaimKind.LEGAL:
        found = evidence.passages.get(id)
        if found is None:
            raise _Refused(ClaimRefusal.SECTION_NOT_RETRIEVED)
        if not _served(found, evidence.as_of):
            raise _Refused(ClaimRefusal.SECTION_NOT_SERVED)
        return SectionCitation(section_version_id=id)
    ref = evidence.object_ref(id)
    if ref is None:
        raise _Refused(ClaimRefusal.OBJECT_NOT_RETURNED)
    return ObjectCitation(object=ref)


def _served(found: Passage, as_of: date) -> bool:
    """In force on `as_of`, validity half-open (ADR-0020), and not a repeal: a repealed section
    is said, not cited (ADR-0024)."""
    in_force = found.valid_from <= as_of and (found.valid_to is None or as_of < found.valid_to)
    return in_force and not found.repealed


def _parts(
    written: ModelClaim, evidence: RunEvidence, handles: Handles, sources: SlotSources
) -> tuple[tuple[ClaimPart, ...], tuple[ResolvedSlot, ...]]:
    parts: list[ClaimPart] = []
    slots: list[ResolvedSlot] = []
    for part in written.parts:
        if isinstance(part, ModelText):
            try:
                parts.append(TextRun(text=part.text))
            except ValidationError:
                # The schema's length limits match TextRun's, so only a digit gets here.
                raise _Refused(ClaimRefusal.DIGIT) from None
            continue
        ref = None if part.ref is None else _resolve(part.ref, handles)
        if ref is not None and evidence.object_ref(ref) is None:
            raise _Refused(ClaimRefusal.OBJECT_NOT_RETURNED)
        try:
            value_slot = ValueSlot(slot=part.slot, ref=ref)
        except ValidationError:
            raise _Refused(ClaimRefusal.UNRESOLVED_SLOT) from None
        resolved = resolve_slot(value_slot, sources)
        if resolved is None:
            raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
        if resolved.ref is None or evidence.object_ref(resolved.ref) is None:
            # The subject decision too must be one the run returned or the caller added.
            raise _Refused(ClaimRefusal.OBJECT_NOT_RETURNED)
        # Stored with the object's id, so a later read needs no subject.
        parts.append(ValueSlot(slot=resolved.slot, ref=resolved.ref))
        slots.append(resolved)
    return tuple(parts), tuple(slots)
