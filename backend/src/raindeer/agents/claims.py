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

The What if assistant writes `WhatIfClaim`s (ADR-0033, task 11.4): the same checks, a fourth kind
`calculation` citing a simulation the run's scenario tools returned or an estimate of the same
answer, and slots over those results (`SIMULATION_SLOT_NAMES`, `estimate.value`) and over the
reviewed parameters `get_parameters` returned (`parameter.value`).
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.agents.handles import ESTIMATE_CITE, HANDLE, Handles
from raindeer.agents.tools import ToolOutput, ToolParameter, ToolSimulation, ToolText
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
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
from raindeer.domain.corpus import (
    CorpusParameterSource,
    Language,
    ParameterUnit,
    ServedParameter,
)
from raindeer.domain.estimates import Estimate, EstimateUnit
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import DecisionField
from raindeer.domain.models import Deadline, Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import SCENARIO_MONTHS
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus
from raindeer.domain.values import (
    DateValue,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.engines.rules.assess import BENEFITS
from raindeer.engines.scenarios import ChangesResult, ScenarioResult
from raindeer.queries._items import decision_provenance
from raindeer.queries._view import Sourced
from raindeer.queries.scenarios import changes_result_view, result_view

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
    # What if claims (ADR-0033): a cite or a slot names a simulation, a parameter or an estimate
    # the run doesn't hold; a slot reads a result its claim doesn't cite.
    RESULT_NOT_RETURNED = "result_not_returned"
    RESULT_NOT_CITED = "result_not_cited"


# --- what the run returned ---------------------------------------------------------------------


@dataclass
class RunEvidence:
    """What a run's tools returned: the passages by section version and, for each object, every
    distinct output that returned it (redacted or public, as the model read it): a summary in a
    list and the object's own detail are both what the model knew. The caller adds the objects it
    put in the first messages itself.

    A What if run (ADR-0033) also keeps the simulations and the parameters its scenario tools
    returned, by id, and the estimates that passed their checks, by the name its claims cite them
    by (`estimate-N`, added by the caller)."""

    as_of: date
    # The corpus wording the run reads (the tools' `language`).
    language: Language
    passages: dict[UUID, Passage] = field(default_factory=dict)
    objects: dict[ObjectRef, tuple[ToolText, ...]] = field(default_factory=dict, repr=False)
    simulations: dict[UUID, ToolSimulation] = field(default_factory=dict, repr=False)
    parameters: dict[UUID, ToolParameter] = field(default_factory=dict, repr=False)
    estimates: dict[str, Estimate] = field(default_factory=dict, repr=False)

    def add(self, output: ToolOutput) -> None:
        for found in output.passages:
            self.passages.setdefault(found.section_version_id, found)
        for ref in output.objects:
            self.add_object(ref, output.text)
        for result in output.results:
            if isinstance(result, ToolSimulation):
                self.simulations.setdefault(result.simulation.id, result)
            else:
                self.parameters.setdefault(result.id, result)

    def add_estimate(self, cite: str, estimate: Estimate) -> None:
        """An estimate that passed its checks, under `estimate_cite(position)`."""
        if not ESTIMATE_CITE.fullmatch(cite):
            raise ValueError("an estimate is cited as estimate-N")
        self.estimates[cite] = estimate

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
            parts.append(_text_run(part))
            continue
        resolved = _object_slot(part, evidence, handles, sources)
        # Stored with the object's id, so a later read needs no subject.
        parts.append(ValueSlot(slot=resolved.slot, ref=resolved.ref))
        slots.append(resolved)
    return tuple(parts), tuple(slots)


def _text_run(part: ModelText) -> TextRun:
    try:
        return TextRun(text=part.text)
    except ValidationError:
        # The schema's length limits match TextRun's, so only a digit gets here.
        raise _Refused(ClaimRefusal.DIGIT) from None


def _object_slot(
    part: ModelSlot, evidence: RunEvidence, handles: Handles, sources: SlotSources
) -> ResolvedSlot:
    """A slot reading a stored object the run returned (`SLOT_READERS`)."""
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
    return resolved


# --- the What if assistant's claims (ADR-0033, task 11.4) --------------------------------------


class WhatIfClaimKind(StrEnum):
    """What a What if sentence cites: section versions, case-file objects, catalog entries, or
    (`calculation`) simulations and estimates of the same answer."""

    LEGAL = "legal"
    CASE = "case"
    CATALOG = "catalog"
    CALCULATION = "calculation"


class WhatIfClaim(_Written):
    """One sentence of a What if answer. A calculation claim cites simulations by their handles
    and estimates of the same answer as `estimate-N`; its slots name their values, and a slot
    without a ref reads the one result of its kind the claim cites."""

    kind: WhatIfClaimKind
    parts: list[ModelPart] = Field(min_length=1, max_length=40)
    # Handles of section versions (`legal`), objects (`case`) or simulations (`calculation`),
    # `estimate-N` (`calculation`), or catalog entries (`catalog`).
    cites: list[str] = Field(min_length=1, max_length=8)


@dataclass(frozen=True)
class SlotValue:
    """The value a What if slot names, with its unit and provenance."""

    value: FactValue
    unit: SlotUnit | None
    provenance: ProvenanceKind


PARAMETER_SLOT: Final = "parameter.value"
ESTIMATE_SLOT: Final = "estimate.value"
_SIDES: Final = ("baseline", "scenario", "difference")
_MONTH_TOTALS: Final = ("baseline_total", "scenario_total", "total_difference")


def _simulation_slot_names() -> frozenset[str]:
    names = {"simulation.total_difference"}
    for number in range(1, SCENARIO_MONTHS + 1):
        prefix = f"simulation.m{number}"
        names.add(f"{prefix}.wages")
        names.update(f"{prefix}.{total}" for total in _MONTH_TOTALS)
        names.update(f"{prefix}.{benefit}.{side}" for benefit in BENEFITS for side in _SIDES)
    return frozenset(names)


# A month's amounts are per month: wages (the scenario's), each benefit's baseline, scenario and
# difference, and the month's totals; `simulation.total_difference` is the six months' sum.
SIMULATION_SLOT_NAMES: Final = _simulation_slot_names()


def _put(
    values: dict[str, SlotValue], name: str, sourced: Sourced[Money] | None, unit: SlotUnit | None
) -> None:
    if sourced is not None:
        values[name] = SlotValue(MoneyValue(value=sourced.value), unit, sourced.provenance)


def simulation_values(result: ScenarioResult | ChangesResult) -> dict[str, SlotValue]:
    """Every simulation slot that has a value, read from the result as the thread's view serves
    it (`queries.scenarios`), so a slot shows the amount and provenance the simulation shows."""
    view = (
        result_view(result, {})
        if isinstance(result, ScenarioResult)
        else changes_result_view(result, {})
    )
    values: dict[str, SlotValue] = {}
    _put(values, "simulation.total_difference", view.total_difference, None)
    monthly = SlotUnit.EUR_PER_MONTH
    for number, month in enumerate(view.months, start=1):
        prefix = f"simulation.m{number}"
        _put(values, f"{prefix}.wages", month.scenario_wages, monthly)
        _put(values, f"{prefix}.baseline_total", month.baseline_total, monthly)
        _put(values, f"{prefix}.scenario_total", month.scenario_total, monthly)
        _put(values, f"{prefix}.total_difference", month.total_difference, monthly)
        for item in month.benefits:
            benefit = f"{prefix}.{item.benefit.value}"
            _put(values, f"{benefit}.baseline", item.baseline.amount, monthly)
            _put(values, f"{benefit}.scenario", item.scenario.amount, monthly)
            _put(values, f"{benefit}.difference", item.difference, monthly)
    return values


def parameter_value(parameter: ServedParameter) -> SlotValue | None:
    """A reviewed parameter's value as a slot shows it, written in its source: euros in whole
    cents (no unit: its name says per what) or whole days. None for a per cent or a fraction of a
    day or a cent, which no slot type shows."""
    value = parameter.value
    # `document`: the section its claim must cite is the document (L6); a parameter's slot opens
    # no provenance drawer (only decision and deadline slots do), so no link follows its id.
    match parameter.unit:
        case ParameterUnit.EUR:
            cents = value * 100
            if cents != cents.to_integral_value():
                return None
            money = MoneyValue(value=Money(cents=int(cents)))
            return SlotValue(money, None, ProvenanceKind.DOCUMENT)
        case ParameterUnit.DAYS:
            if value != value.to_integral_value():
                return None
            return SlotValue(IntegerValue(value=int(value)), SlotUnit.DAYS, ProvenanceKind.DOCUMENT)
        case ParameterUnit.PERCENT:
            return None


def estimate_value(estimate: Estimate) -> SlotValue:
    """An estimate's amount: an AI estimate (ADR-0033)."""
    unit = SlotUnit.EUR_PER_MONTH if estimate.unit is EstimateUnit.EUR_PER_MONTH else None
    return SlotValue(MoneyValue(value=estimate.amount), unit, ProvenanceKind.AI_ESTIMATE)


def check_what_if_claim(
    written: WhatIfClaim,
    evidence: RunEvidence,
    handles: Handles,
    sources: SlotSources,
    *,
    catalog: Collection[str] = frozenset(),
) -> CheckedClaim | ClaimRefusal:
    """`written` as a domain claim, or the first check it fails: a chat claim's checks, and
    - a calculation claim cites only simulations the run's tools returned and estimates in the
      evidence (`result_not_returned` otherwise), and its slots read only results it cites
      (`result_not_cited`); no other claim shows a result's value;
    - `parameter.value` reads a parameter `get_parameters` returned, in a legal claim only that
      cites the section version the parameter is written in (`result_not_cited` otherwise)."""
    try:
        if written.kind is WhatIfClaimKind.CALCULATION:
            citations: tuple[CitationRef, ...] = tuple(
                _result_citation(cite, evidence, handles) for cite in dict.fromkeys(written.cites)
            )
        else:
            written_kind = ClaimKind(written.kind.value)
            citations = tuple(
                _citation(written_kind, cite, evidence, handles, catalog)
                for cite in dict.fromkeys(written.cites)
            )
        parts, slots = _what_if_parts(written, citations, evidence, handles, sources)
    except _Refused as refused:
        return refused.reason
    kind = DomainClaimKind(written.kind.value)
    return CheckedClaim(Claim(kind=kind, parts=parts, citations=citations), slots)


def _result_id(ref: str, evidence: RunEvidence, handles: Handles) -> UUID:
    """The estimate `estimate-N` names, or the id a handle stands for."""
    if ESTIMATE_CITE.fullmatch(ref):
        estimate = evidence.estimates.get(ref)
        if estimate is None:
            # Not written, or dropped by its checks: a claim on it goes with it.
            raise _Refused(ClaimRefusal.RESULT_NOT_RETURNED)
        return estimate.id
    return _resolve(ref, handles)


def _result_citation(cite: str, evidence: RunEvidence, handles: Handles) -> CalculationCitation:
    id = _result_id(cite, evidence, handles)
    if id in evidence.simulations:
        return CalculationCitation(result=CalculationResult.SIMULATION, result_id=id)
    if any(estimate.id == id for estimate in evidence.estimates.values()):
        return CalculationCitation(result=CalculationResult.ESTIMATE, result_id=id)
    raise _Refused(ClaimRefusal.RESULT_NOT_RETURNED)


def _what_if_parts(
    written: WhatIfClaim,
    citations: tuple[CitationRef, ...],
    evidence: RunEvidence,
    handles: Handles,
    sources: SlotSources,
) -> tuple[tuple[ClaimPart, ...], tuple[ResolvedSlot, ...]]:
    cited = {c.result_id: c.result for c in citations if isinstance(c, CalculationCitation)}
    calculation = written.kind is WhatIfClaimKind.CALCULATION
    parts: list[ClaimPart] = []
    slots: list[ResolvedSlot] = []
    for part in written.parts:
        if isinstance(part, ModelText):
            parts.append(_text_run(part))
            continue
        if part.slot.split(".")[0] in ("simulation", "estimate"):
            resolved = _result_slot(part, cited, evidence, handles)
        elif calculation:
            # A calculation claim's slots read only the results it cites (ADR-0033).
            raise _Refused(ClaimRefusal.RESULT_NOT_CITED)
        elif part.slot == PARAMETER_SLOT:
            resolved = _parameter_slot(part, written.kind, citations, evidence, handles)
        else:
            resolved = _object_slot(part, evidence, handles, sources)
        parts.append(ValueSlot(slot=resolved.slot, ref=resolved.ref))
        slots.append(resolved)
    return tuple(parts), tuple(slots)


def _result_slot(
    part: ModelSlot,
    cited: Mapping[UUID, CalculationResult],
    evidence: RunEvidence,
    handles: Handles,
) -> ResolvedSlot:
    """A simulation's or an estimate's value, from a result the claim cites."""
    if not cited:
        raise _Refused(ClaimRefusal.RESULT_NOT_CITED)
    simulation = part.slot.startswith("simulation.")
    expected = CalculationResult.SIMULATION if simulation else CalculationResult.ESTIMATE
    if part.ref is None:
        candidates = [id for id, kind in cited.items() if kind is expected]
        if len(candidates) != 1:
            raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
        (id,) = candidates
    else:
        id = _result_id(part.ref, evidence, handles)
        if id not in cited:
            raise _Refused(ClaimRefusal.RESULT_NOT_CITED)
    if cited[id] is not expected:
        raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
    if simulation:
        found = simulation_values(evidence.simulations[id].result).get(part.slot)
    else:
        estimate = next(e for e in evidence.estimates.values() if e.id == id)
        found = estimate_value(estimate) if part.slot == ESTIMATE_SLOT else None
    if found is None:
        raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
    return ResolvedSlot(
        slot=part.slot, ref=id, value=found.value, unit=found.unit, provenance=found.provenance
    )


def _parameter_slot(
    part: ModelSlot,
    kind: WhatIfClaimKind,
    citations: tuple[CitationRef, ...],
    evidence: RunEvidence,
    handles: Handles,
) -> ResolvedSlot:
    """A reviewed parameter's value, said in a legal claim that cites the section version it is
    written in: the judge reads it against that passage. A parameter from outside the corpus has
    no passage to read it against, so its value isn't shown (L6)."""
    if kind is not WhatIfClaimKind.LEGAL or part.ref is None:
        raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
    found = evidence.parameters.get(_resolve(part.ref, handles))
    if found is None:
        raise _Refused(ClaimRefusal.RESULT_NOT_RETURNED)
    source = found.parameter.source
    cited = {c.section_version_id for c in citations if isinstance(c, SectionCitation)}
    if not isinstance(source, CorpusParameterSource) or source.section_version_id not in cited:
        raise _Refused(ClaimRefusal.RESULT_NOT_CITED)
    value = parameter_value(found.parameter)
    if value is None:
        raise _Refused(ClaimRefusal.UNRESOLVED_SLOT)
    return ResolvedSlot(
        slot=part.slot,
        ref=found.id,
        value=value.value,
        unit=value.unit,
        provenance=value.provenance,
    )
