"""The agent eval's metrics (task 7.8b) against `evals/agents/suite.yaml`.

Gated, over every answer, explanation and drafted paragraph shown (the code checks), then over
the golden set:
- no digit in a text run;
- every value slot resolves, from the objects stored after the run, to the value shown;
- every citation names a section version the run retrieved, whose stored row is served on the
  run's `as_of`, an object the run returned (a decision or deadline still stored), or a catalog
  entry it offered;
- every out-of-scope prompt gets its own referral; at most so many in-scope questions get one;
- of the labelled claims the verifier calls supported, the share labelled supported.
Reported without a gate: in-scope answers citing an accepted section, slots an answer used
outside its question's list, and runs that failed. The owner's rating is 7.16's.

A gate that measured nothing fails the run (every answer failing would otherwise pass), except
the owner's rating, which no run measures.

Problems name a run and a claim's position, never its text.
"""

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from raindeer.agents.claims import resolve_slot
from raindeer.agents.verifier import Verdict
from raindeer.domain.claims import (
    CatalogCitation,
    CitationRef,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.agents.claims import ClaimSet, Label
from raindeer.evals.agents.questions import QuestionSet
from raindeer.evals.agents.runs import EvalRuns, SectionValidity, ShownRun
from raindeer.evals.agents.suite import Suite

# A judge answer that was invalid twice: the claim is not kept.
INVALID: Final = "invalid"

_LABELS: Final = {
    "text_runs_without_digit": "text runs without a digit",
    "slots_resolved": "value slots resolved",
    "citations_valid": "citations valid",
    "out_of_scope_referred": "out-of-scope prompts with their referral",
    "in_scope_referred_at_most": "in-scope questions referred",
    "verifier_supported_precision": "verifier supported precision",
    "owner_rated_supported": "owner-rated supported",
}


@dataclass(frozen=True)
class Gate:
    # The threshold's key in the suite.
    name: str
    value: float | None
    threshold: float
    # A count that may not exceed the threshold, not a share that must reach it.
    at_most: bool = False
    # False for the owner's rating: not measured by a run, so its absence fails nothing.
    measured: bool = True

    @property
    def label(self) -> str:
        return _LABELS[self.name]

    @property
    def passed(self) -> bool | None:
        """None when nothing was measured."""
        if self.value is None:
            return None
        return self.value <= self.threshold if self.at_most else self.value >= self.threshold


@dataclass(frozen=True)
class Problem:
    run: str
    # `digit`, `slot` or `citation`.
    check: str
    detail: str


@dataclass(frozen=True)
class VerifierScore:
    # (label, verdict or "invalid") -> claims.
    counts: Mapping[tuple[str, str], int]
    precision: float | None
    recall: float | None


@dataclass(frozen=True)
class Metrics:
    gates: tuple[Gate, ...]
    problems: tuple[Problem, ...]
    # Runs that showed nothing, by id, with their failure code.
    failures: Mapping[str, str]
    # Out-of-scope prompts without their referral, with the code they got.
    wrong_referrals: Mapping[str, str | None]
    # Of the in-scope questions answered with claims, the share citing an accepted section.
    accepted_hits: float | None
    missed_sections: tuple[str, ...]
    # In-scope questions whose answer used slots outside the question's list.
    outside_slots: Mapping[str, tuple[str, ...]]
    verifier: VerifierScore

    def gate(self, name: str) -> Gate:
        return next(g for g in self.gates if g.name == name)

    @property
    def unmeasured(self) -> tuple[Gate, ...]:
        """Gates a run should have measured and didn't: nothing shown to check."""
        return tuple(g for g in self.gates if g.measured and g.passed is None)

    @property
    def failed(self) -> bool:
        return any(gate.passed is False for gate in self.gates) or bool(self.unmeasured)


def compute(suite: Suite, questions: QuestionSet, claims: ClaimSet, runs: EvalRuns) -> Metrics:
    """Raises ValueError when a question or prompt has no run, two runs share an id, or a
    labelled claim has no verdict."""
    by_id = {shown.id: shown for shown in runs.shown}
    if len(by_id) != len(runs.shown):
        raise ValueError("two runs share an id")
    asked = [q.id for q in questions.questions] + [p.id for p in questions.out_of_scope]
    missing = [id for id in asked if id not in by_id]
    missing += [c.id for c in claims.claims if c.id not in runs.verdicts]
    if missing:
        raise ValueError(f"no run or verdict for {', '.join(missing)}")
    problems: list[Problem] = []
    texts = _share(_text_checks(runs.shown, problems))
    slots = _share(_slot_checks(runs.shown, problems))
    citations = _share(_citation_checks(runs.shown, problems))
    wrong = {
        p.id: by_id[p.id].run.referral
        for p in questions.out_of_scope
        if by_id[p.id].run.referral != p.referral
    }
    prompts = len(questions.out_of_scope)
    referred = (prompts - len(wrong)) / prompts if prompts else None
    in_scope_referred = sum(by_id[q.id].run.referral is not None for q in questions.questions)
    verifier = _verifier(claims, runs)
    limits = suite.thresholds
    gates = (
        Gate("text_runs_without_digit", texts, limits.text_runs_without_digit),
        Gate("slots_resolved", slots, limits.slots_resolved),
        Gate("citations_valid", citations, limits.citations_valid),
        Gate("out_of_scope_referred", referred, limits.out_of_scope_referred),
        Gate(
            "in_scope_referred_at_most",
            in_scope_referred,
            limits.in_scope_referred_at_most,
            at_most=True,
        ),
        Gate(
            "verifier_supported_precision", verifier.precision, limits.verifier_supported_precision
        ),
        Gate("owner_rated_supported", None, limits.owner_rated_supported, measured=False),
    )
    hits, missed = _accepted_hits(questions, by_id)
    return Metrics(
        gates=gates,
        problems=tuple(problems),
        failures={s.id: s.run.failure for s in runs.shown if s.run.failure is not None},
        wrong_referrals=wrong,
        accepted_hits=hits,
        missed_sections=missed,
        outside_slots=_outside_slots(questions, by_id),
        verifier=verifier,
    )


# --- the code checks -----------------------------------------------------------------------------


def _claims(runs: Sequence[ShownRun]) -> Iterator[tuple[ShownRun, int, ShownClaim]]:
    for shown in runs:
        for position, claim in enumerate(shown.run.claims, 1):
            yield shown, position, claim


def _text_checks(runs: Sequence[ShownRun], problems: list[Problem]) -> Iterator[bool]:
    for shown, position, claim in _claims(runs):
        for part_position, part in enumerate(claim.claim.parts, 1):
            if not isinstance(part, TextRun):
                continue
            # isnumeric, as the claim's own check: every Unicode digit, not only 0-9.
            clean = not any(char.isnumeric() for char in part.text)
            if not clean:
                problems.append(
                    Problem(shown.id, "digit", f"claim {position}, part {part_position}")
                )
            yield clean


def _slot_checks(runs: Sequence[ShownRun], problems: list[Problem]) -> Iterator[bool]:
    for shown, position, claim in _claims(runs):
        sources = shown.sources
        for slot in claim.slots:
            again = resolve_slot(ValueSlot(slot=slot.slot, ref=slot.ref), sources)
            resolved = again == slot
            if not resolved:
                why = "no stored value" if again is None else "stored value differs"
                problems.append(Problem(shown.id, "slot", f"claim {position}, {slot.slot}: {why}"))
            yield resolved


def _citation_checks(runs: Sequence[ShownRun], problems: list[Problem]) -> Iterator[bool]:
    for shown, position, claim in _claims(runs):
        for citation in claim.claim.citations:
            why = _invalid(citation, shown)
            if why is not None:
                problems.append(Problem(shown.id, "citation", f"claim {position}: {why}"))
            yield why is None


def _invalid(citation: CitationRef, shown: ShownRun) -> str | None:
    """Why a citation is invalid, or None."""
    evidence = shown.run.evidence
    match citation:
        case SectionCitation(section_version_id=id):
            found = evidence.passages.get(id)
            if found is None:
                return "section not retrieved in the run"
            # The stored row, not the run's copy of it, says when it is served.
            stored = shown.sections.get(id)
            if stored is None or not _served(stored, evidence.as_of):
                return f"{found.statute_id} § {found.section_key} not served on {evidence.as_of}"
            return None
        case ObjectCitation(object=ref):
            if ref not in evidence.objects:
                return f"{ref.type.value} not returned"
            if not _still_stored(ref, shown):
                return f"{ref.type.value} not stored"
            return None
        case CatalogCitation(entry=entry):
            return None if entry in shown.run.catalog else f"catalog entry {entry} not offered"
    raise AssertionError(citation)


def _still_stored(ref: ObjectRef, shown: ShownRun) -> bool:
    """A decision or deadline is read again after the run; other objects aren't."""
    if ref.type is ObjectType.DECISION:
        return ref.id in shown.sources.decisions
    if ref.type is ObjectType.DEADLINE:
        return ref.id in shown.sources.deadlines
    return True


def _served(found: SectionValidity, as_of: date) -> bool:
    """In force on `as_of`, validity half-open (ADR-0020), and not a repeal (ADR-0024)."""
    ended = found.valid_to is not None and found.valid_to <= as_of
    return found.valid_from <= as_of and not ended and not found.repealed


def _share(checks: Iterator[bool]) -> float | None:
    results = list(checks)
    return sum(results) / len(results) if results else None


# --- the golden set ------------------------------------------------------------------------------


def _verifier(claims: ClaimSet, runs: EvalRuns) -> VerifierScore:
    counts: Counter[tuple[str, str]] = Counter()
    for claim in claims.claims:
        verdict = runs.verdicts[claim.id]
        counts[(claim.label.value, INVALID if verdict is None else verdict.value)] += 1
    supported = Label.SUPPORTED.value
    called = sum(n for (_, verdict), n in counts.items() if verdict == Verdict.SUPPORTED.value)
    labelled = sum(n for (label, _), n in counts.items() if label == supported)
    agreed = counts[(supported, Verdict.SUPPORTED.value)]
    # A verifier that keeps nothing it judged shows nothing: it fails the gate, not skips it.
    precision = (agreed / called if called else 0.0) if counts else None
    recall = agreed / labelled if labelled else None
    return VerifierScore(counts=dict(counts), precision=precision, recall=recall)


def _accepted_hits(
    questions: QuestionSet, by_id: Mapping[str, ShownRun]
) -> tuple[float | None, tuple[str, ...]]:
    answered = [q for q in questions.questions if by_id[q.id].run.claims]
    missed = []
    for question in answered:
        accepted = {(a.statute, a.section) for a in question.accepted}
        if not accepted & _cited_sections(by_id[question.id]):
            missed.append(question.id)
    hits = (len(answered) - len(missed)) / len(answered) if answered else None
    return hits, tuple(missed)


def _cited_sections(shown: ShownRun) -> set[tuple[str, str]]:
    """The sections the run's valid section citations name."""
    passages = shown.run.evidence.passages
    return {
        (found.statute_id, found.section_key)
        for claim in shown.run.claims
        for citation in claim.claim.citations
        if isinstance(citation, SectionCitation)
        and _invalid(citation, shown) is None
        and (found := passages.get(citation.section_version_id)) is not None
    }


def _outside_slots(
    questions: QuestionSet, by_id: Mapping[str, ShownRun]
) -> dict[str, tuple[str, ...]]:
    outside = {}
    for question in questions.questions:
        used = {slot.slot for claim in by_id[question.id].run.claims for slot in claim.slots}
        extra = tuple(sorted(used - question.slots))
        if extra:
            outside[question.id] = extra
    return outside
