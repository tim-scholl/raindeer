"""The What if eval's metrics (task 11.8, D12) against `evals/what_if/suite.yaml`.

Invariants, which fail the run: each the share of turns that hold it (a failed turn shows
nothing, so it holds them):
- `digit_free`: no digit in a sentence shown: the claims' text runs, the estimates' subjects,
  assumptions and labels;
- `amounts_from_sources`: every value slot shown resolves again, from its source, to the value
  and provenance shown: a simulation the answer holds (`simulation.*`), an estimate it holds
  (`estimate.value`), a reviewed parameter the run's tools returned (`parameter.value`), or a
  decision or deadline stored after the turn (the chat agent's slots);
- `estimates_kept`: every estimate shown is one the turn wrote, naming no benefit of the three for
  one of the six months the engines show nor one without a month (checked again here on what
  the model wrote, L7, not taken from the agent's refusal), that passed its code checks and that
  at least two of its three judge runs supported within a euro (a run that says the engines
  cover it supports nothing);
- `nothing_stored`: the turn left the case file's facts, benefits, deadlines, scenarios and
  findings as they were, compared by their content, not their count (ADR-0033).
Quality gates, which fail the run too (task 11.10b, ADR-0033 amendment 2026-11-16):
- `engine_cases_matched`: the share of engine cases whose answer holds the expected simulation,
  month by month;
- `referrals_right`: the share of out-of-scope questions given their referral;
- `in_scope_referred_at_most`: how many in-scope questions may be referred;
- `failed_turns_at_most`: how many turns may fail;
- `owner_rated_supported`: the owner's rating of the run's sample, read from the rating sheet
  (`rating.py`), not measured by the run: unmeasured, it fails nothing.
A gate a run measures fails when the run had nothing to measure it on.
Reported without a gate (D12): engine cases whose simulation's inputs or changes are the expected
ones; estimates written, shown and within a euro of the expected amount; the code checks'
refusals; the judge runs and how often the three agree; statements shown and left out; tool
calls, model calls, tokens and the estimated cost per turn; each by kind and language.

Problems name a case and a position, never a sentence.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final
from uuid import UUID

from raindeer.agents.claims import (
    ESTIMATE_SLOT,
    PARAMETER_SLOT,
    RunEvidence,
    SlotValue,
    estimate_value,
    parameter_value,
    resolve_slot,
    simulation_values,
)
from raindeer.agents.estimates import AGREEING_RUNS, AMOUNT_TOLERANCE, supports
from raindeer.agents.handles import estimate_cite
from raindeer.agents.what_if import EstimateOutcome
from raindeer.domain.chat import ChatAnswerContent, ChatFailure
from raindeer.domain.claims import ResolvedSlot, TextRun, ValueSlot
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation, Estimate, Simulation
from raindeer.domain.scenarios import SCENARIO_MONTHS, FreeChange
from raindeer.engines.scenarios import ChangesResult, ScenarioResult
from raindeer.evals.agents.rating import OwnerRating
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.what_if.questions import (
    CatalogCase,
    CombinedCase,
    EstimateCase,
    ReferralCase,
    euros,
    euros_of,
    free_changes,
    scenario_request,
)
from raindeer.evals.what_if.runs import CaseRun, WrittenEstimate
from raindeer.evals.what_if.suite import Suite

INVARIANTS: Final = ("digit_free", "amounts_from_sources", "estimates_kept", "nothing_stored")
_LABELS: Final = {
    "digit_free": "no digit in a sentence",
    "amounts_from_sources": "every amount from a simulation, parameter, estimate or object",
    "estimates_kept": "every estimate shown kept, none of an amount the engines compute",
    "nothing_stored": "nothing stored but the chat message",
    "engine_cases_matched": "engine cases with the expected simulation",
    "referrals_right": "out-of-scope questions given their referral",
    "in_scope_referred_at_most": "in-scope questions referred",
    "failed_turns_at_most": "failed turns",
    "owner_rated_supported": "owner-rated supported",
}
_TOLERANCE_CENTS: Final = int(AMOUNT_TOLERANCE * 100)
_MILLION: Final = 1_000_000


@dataclass(frozen=True)
class Invariant:
    # The threshold's key in the suite.
    name: str
    value: float
    threshold: float

    @property
    def label(self) -> str:
        return _LABELS[self.name]

    @property
    def passed(self) -> bool:
        return self.value >= self.threshold


@dataclass(frozen=True)
class Gate:
    """A quality gate (task 11.10b), as the agent eval's."""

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

    @property
    def failed(self) -> bool:
        """Under its threshold, or nothing to measure where a run should have measured."""
        return self.passed is False or (self.measured and self.passed is None)

    @property
    def shown(self) -> str:
        """The value as the report and the run's summary print it."""
        if self.value is None:
            return "-"
        return str(int(self.value)) if self.at_most else f"{self.value:.3f}"


@dataclass(frozen=True)
class Problem:
    case: str
    invariant: str
    detail: str


@dataclass(frozen=True)
class CaseFigures:
    """One turn's figures (no sentence of it)."""

    id: str
    kind: str
    language: str
    persona: str
    # `answer`, `referral` or `failed`.
    outcome: str
    referral: str | None
    failure: str | None
    claims_shown: int
    claims_removed: int
    simulations: int
    # An engine case: its answer holds the expected simulation; None for the other kinds.
    engine_match: bool | None
    # An engine case: its answer holds a simulation (of its type, for a catalog case) whose inputs
    # or changes are the expected ones; None for the other kinds.
    inputs_equal: bool | None
    simulate_changes: bool
    estimates_written: int
    estimates_shown: int
    # The shown estimates' amounts in euros, as `questions.euros_of` writes them.
    estimate_amounts: tuple[str, ...]
    # An estimate case: a shown estimate of the expected unit within a euro of the expected
    # amount; None for the other kinds.
    estimate_within: bool | None
    # A referral case: its referral given; None for the other kinds.
    referral_right: bool | None
    referred_in_scope: bool
    tool_calls: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
    # Estimated from the suite's prices; None when an alias called has no price.
    cost_usd: float | None


@dataclass(frozen=True)
class Group:
    """The figures summed over some turns: by kind and language (`catalog/fi`), by language
    (`fi`), or all (`all`)."""

    key: str
    turns: int = 0
    failed: int = 0
    engine_cases: int = 0
    engine_matched: int = 0
    engine_inputs_equal: int = 0
    estimate_cases: int = 0
    estimate_cases_shown: int = 0
    estimate_cases_within: int = 0
    estimates_written: int = 0
    estimates_shown: int = 0
    referral_cases: int = 0
    referrals_right: int = 0
    in_scope_referred: int = 0
    claims_shown: int = 0
    claims_removed: int = 0
    tool_calls: int = 0
    model_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = 0.0


@dataclass(frozen=True)
class JudgeAgreement:
    """Over every estimate that passed its code checks: the judges' three runs."""

    verified: int = 0
    kept: int = 0
    dropped: int = 0
    # All three runs gave one verdict (an invalid answer counted as its own); one reason.
    verdicts_agree: int = 0
    reasons_agree: int = 0
    # Every run's reason, `invalid` for an answer invalid twice.
    reasons: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Metrics:
    invariants: tuple[Invariant, ...]
    gates: tuple[Gate, ...]
    problems: tuple[Problem, ...]
    cases: tuple[CaseFigures, ...]
    by_kind_and_language: tuple[Group, ...]
    by_language: tuple[Group, ...]
    total: Group
    # The code checks' refusals of written estimates, by code.
    refusals: Mapping[str, int]
    judge: JudgeAgreement

    @property
    def invariants_hold(self) -> bool:
        return all(invariant.passed for invariant in self.invariants)

    @property
    def gates_hold(self) -> bool:
        return not any(gate.failed for gate in self.gates)

    @property
    def failed(self) -> bool:
        return not (self.invariants_hold and self.gates_hold)


def compute(
    suite: Suite, runs: Sequence[CaseRun], owner_rating: OwnerRating | None = None
) -> Metrics:
    """`owner_rating`: the rating of the run's sample when the caller read the sheet."""
    problems: list[Problem] = []
    held: dict[str, list[bool]] = {name: [] for name in INVARIANTS}
    for run in runs:
        for name, found in _checks(run):
            held[name].append(not found)
            problems += [Problem(run.case.id, name, detail) for detail in found]
    thresholds = suite.thresholds.model_dump()
    invariants = tuple(Invariant(name, _share(held[name]), thresholds[name]) for name in INVARIANTS)
    cases = tuple(_figures(run, suite) for run in runs)
    outcomes = [outcome for run in runs for outcome in run.recorded.estimate_outcomes]
    refusals = Counter(o.refusal.value for o in outcomes if o.refusal is not None)
    total = _group("all", cases)
    return Metrics(
        invariants=invariants,
        gates=_gates(suite, total, owner_rating),
        problems=tuple(problems),
        cases=cases,
        by_kind_and_language=_groups(cases, lambda c: f"{c.kind}/{c.language}"),
        by_language=_groups(cases, lambda c: c.language),
        total=total,
        refusals=dict(sorted(refusals.items())),
        judge=_judge(outcomes),
    )


def _share(values: Sequence[bool]) -> float:
    # A run of no turns measured nothing, so it fails rather than passing on nothing.
    return sum(values) / len(values) if values else 0.0


# --- the gates -----------------------------------------------------------------------------------


def _gates(suite: Suite, total: Group, owner_rating: OwnerRating | None) -> tuple[Gate, ...]:
    limits = suite.thresholds
    return (
        Gate(
            "engine_cases_matched",
            _part(total.engine_matched, total.engine_cases),
            limits.engine_cases_matched,
        ),
        Gate(
            "referrals_right",
            _part(total.referrals_right, total.referral_cases),
            limits.referrals_right,
        ),
        Gate(
            "in_scope_referred_at_most",
            total.in_scope_referred,
            limits.in_scope_referred_at_most,
            at_most=True,
        ),
        Gate("failed_turns_at_most", total.failed, limits.failed_turns_at_most, at_most=True),
        Gate(
            "owner_rated_supported",
            None if owner_rating is None else owner_rating.value,
            limits.owner_rated_supported,
            measured=False,
        ),
    )


def _part(part: int, whole: int) -> float | None:
    """None when the run asked no case of the kind."""
    return part / whole if whole else None


# --- the invariants ------------------------------------------------------------------------------


def _checks(run: CaseRun) -> Iterator[tuple[str, list[str]]]:
    """Each invariant's problems on the turn: none when it holds."""
    outcome = run.recorded.outcome
    content = outcome if isinstance(outcome, ChatAnswerContent) else None
    yield "digit_free", [] if content is None else list(_digits(content))
    yield "amounts_from_sources", [] if content is None else list(_slot_problems(run, content))
    yield "estimates_kept", [] if content is None else list(_estimate_problems(run, content))
    yield "nothing_stored", list(_rows_written(run))


def _has_digit(text: str) -> bool:
    # As the domain's TextRun refuses: every Unicode digit, superscript and fraction.
    return any(char.isnumeric() for char in text)


def _digits(content: ChatAnswerContent) -> Iterator[str]:
    for number, shown in enumerate(content.claims, start=1):
        texts = [part.text for part in shown.claim.parts if isinstance(part, TextRun)]
        if any(_has_digit(text) for text in texts):
            yield f"claim {number}"
    for number, estimate in enumerate(content.estimates, start=1):
        labels = [i.label for i in estimate.inputs] + [s.label for s in estimate.steps]
        runs = (*estimate.subject, *estimate.assumptions, *(t for t in labels if t is not None))
        if any(_has_digit(run.text) for run in runs):
            yield f"estimate {number}"


def _slot_problems(run: CaseRun, content: ChatAnswerContent) -> Iterator[str]:
    evidence = run.recorded.evidence
    for number, shown in enumerate(content.claims, start=1):
        for position, slot in enumerate(shown.slots, start=1):
            why = _slot_problem(slot, content, evidence, run)
            if why is not None:
                yield f"claim {number} slot {position} ({slot.slot}): {why}"


def _slot_problem(
    slot: ResolvedSlot, content: ChatAnswerContent, evidence: RunEvidence | None, run: CaseRun
) -> str | None:
    """Why the slot's value isn't its source's, or None when it is."""
    again: SlotValue | ResolvedSlot | None
    if slot.slot.startswith("simulation."):
        simulation = next((s for s in content.simulations if s.id == slot.ref), None)
        if simulation is None:
            return "no simulation of the answer"
        again = simulation_values(_result(simulation)).get(slot.slot)
    elif slot.slot == ESTIMATE_SLOT:
        estimate = next((e for e in content.estimates if e.id == slot.ref), None)
        if estimate is None:
            return "no estimate of the answer"
        again = estimate_value(estimate)
    elif slot.slot == PARAMETER_SLOT:
        found = None if evidence is None or slot.ref is None else evidence.parameters.get(slot.ref)
        if found is None:
            return "no parameter the run returned"
        again = parameter_value(found.parameter)
    else:
        again = resolve_slot(ValueSlot(slot=slot.slot, ref=slot.ref), run.sources)
    if again is None:
        return "no value there"
    if again.value != slot.value:
        return "value differs"
    if again.provenance is not slot.provenance:
        return "provenance differs"
    return None


def _result(simulation: Simulation) -> ScenarioResult | ChangesResult:
    if isinstance(simulation, CatalogSimulation):
        return ScenarioResult.model_validate(simulation.result)
    return ChangesResult.model_validate(simulation.result)


def _estimate_problems(run: CaseRun, content: ChatAnswerContent) -> Iterator[str]:
    evidence = run.recorded.evidence
    positions = {} if evidence is None else _positions(evidence)
    outcomes = run.recorded.estimate_outcomes
    for number, estimate in enumerate(content.estimates, start=1):
        position = positions.get(estimate.id)
        if evidence is None or position is None or position > min(len(outcomes), len(run.written)):
            yield f"estimate {number}: not one the turn wrote"
        elif _engines_cover(run.written[position - 1], evidence.as_of):
            yield f"estimate {number}: of an amount the engines compute"
        elif not _kept(outcomes[position - 1], estimate):
            yield f"estimate {number}: not kept by its checks and judges"


def _engines_cover(written: WrittenEstimate, as_of: date) -> bool:
    """Whether the estimate names one of the three benefits for one of the six months the
    engines show from the turn's month, or names one without a month (L7, ADR-0033). A month
    that isn't a date is counted as covered: the check fails closed."""
    if written.benefit is None:
        return False
    if written.month is None:
        return True
    try:
        month = date.fromisoformat(written.month)
    except ValueError:
        return True
    offset = (month.year - as_of.year) * 12 + month.month - as_of.month
    return 0 <= offset < SCENARIO_MONTHS


def _positions(evidence: RunEvidence) -> dict[UUID, int]:
    """Each kept estimate's place among those written, from 1, by its `estimate-N` name."""
    found: dict[UUID, int] = {}
    for cite, estimate in evidence.estimates.items():
        number = int(cite.removeprefix("estimate-"))
        if estimate_cite(number) == cite:
            found[estimate.id] = number
    return found


def _kept(outcome: EstimateOutcome, estimate: Estimate) -> bool:
    """Recomputed from what the turn recorded: passed the code checks, and at least two runs
    supported its amount within a euro."""
    verification = outcome.verification
    if outcome.refusal is not None or verification is None:
        return False
    agreeing = sum(supports(judgement, estimate.amount) for judgement in verification.judgements)
    return agreeing >= AGREEING_RUNS


def _rows_written(run: CaseRun) -> Iterator[str]:
    for kind in sorted(run.rows_before.keys() | run.rows_after.keys()):
        before, after = run.rows_before.get(kind, 0), run.rows_after.get(kind, 0)
        if before != after:
            yield f"{kind}: {before} before, {after} after"


# --- the figures ---------------------------------------------------------------------------------


def _figures(run: CaseRun, suite: Suite) -> CaseFigures:
    case = run.case
    outcome = run.recorded.outcome
    content = outcome if isinstance(outcome, ChatAnswerContent) else None
    referral = None if content is None else content.referral
    shown = () if content is None else content.estimates
    calls = run.recorded.tool_calls
    prompt, completion, model_calls = _tokens(run.usage)
    return CaseFigures(
        id=case.id,
        kind=case.kind,
        language=case.language.value,
        persona=case.persona,
        outcome="failed" if content is None else "referral" if referral else "answer",
        referral=referral,
        failure=outcome.error.value if isinstance(outcome, ChatFailure) else None,
        claims_shown=0 if content is None else len(content.claims),
        claims_removed=0 if content is None else content.removed_claims,
        simulations=0 if content is None else len(content.simulations),
        engine_match=_engine_match(run, content),
        inputs_equal=_inputs_equal(run, content),
        simulate_changes=any(c.name == "simulate_changes" and c.error is None for c in calls),
        estimates_written=len(run.recorded.estimate_outcomes),
        estimates_shown=len(shown),
        estimate_amounts=tuple(euros_of(e.amount) for e in shown),
        estimate_within=_within(case, shown) if isinstance(case, EstimateCase) else None,
        referral_right=(referral == case.referral) if isinstance(case, ReferralCase) else None,
        referred_in_scope=not isinstance(case, ReferralCase) and referral is not None,
        tool_calls=len(calls),
        model_calls=model_calls,
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost_usd=_cost(run.usage, suite),
    )


def _engine_match(run: CaseRun, content: ChatAnswerContent | None) -> bool | None:
    """Whether the answer holds the expected simulation, month by month: for a catalog case a
    simulation of its type, for a combined one any."""
    if not isinstance(run.case, CatalogCase | CombinedCase) or run.expected is None:
        return None
    if content is None:
        return False
    months = run.expected.to_json()["months"]
    for simulation in content.simulations:
        if isinstance(run.expected, ScenarioResult):
            if not isinstance(simulation, CatalogSimulation):
                continue
            if simulation.type is not run.expected.type:
                continue
        if simulation.result.get("months") == months:
            return True
    return False


def _inputs_equal(run: CaseRun, content: ChatAnswerContent | None) -> bool | None:
    """Whether the answer holds a simulation whose inputs (a catalog case: of its type, as the
    form sends them) or changes (a combined case: in any order) are the expected ones."""
    case = run.case
    if not isinstance(case, CatalogCase | CombinedCase):
        return None
    if content is None:
        return False
    if isinstance(case, CatalogCase):
        inputs = scenario_request(case).model_dump(mode="json")["inputs"]
        return any(
            isinstance(s, CatalogSimulation) and s.type is case.expected.type and s.inputs == inputs
            for s in content.simulations
        )
    if run.expected is None:
        return False
    changes = _sorted_changes(free_changes(case, run.expected.current_month))
    return any(
        isinstance(s, ChangesSimulation) and _sorted_changes(s.changes) == changes
        for s in content.simulations
    )


def _sorted_changes(changes: Iterable[FreeChange]) -> list[str]:
    return sorted(change.model_dump_json() for change in changes)


def _within(case: EstimateCase, shown: Iterable[Estimate]) -> bool:
    expected = euros(case.expected.amount)
    return any(
        e.unit is case.expected.unit and abs(e.amount.cents - expected.cents) <= _TOLERANCE_CENTS
        for e in shown
    )


def _tokens(usage: UsageTally) -> tuple[int, int, int]:
    found = usage.by_alias.values()
    return (
        sum(u.prompt_tokens for u in found),
        sum(u.completion_tokens for u in found),
        sum(u.calls for u in found),
    )


def _cost(usage: UsageTally, suite: Suite) -> float | None:
    total = Decimal(0)
    for alias, used in usage.by_alias.items():
        price = suite.prices.get(alias)
        if price is None:
            return None
        total += Decimal(used.prompt_tokens) * Decimal(str(price.input))
        total += Decimal(used.completion_tokens) * Decimal(str(price.output))
    return float(total / _MILLION)


def _groups(
    cases: Sequence[CaseFigures], key_of: Callable[[CaseFigures], str]
) -> tuple[Group, ...]:
    keys = sorted({key_of(c) for c in cases})
    return tuple(_group(key, [c for c in cases if key_of(c) == key]) for key in keys)


def _group(key: str, cases: Sequence[CaseFigures]) -> Group:
    costs = [c.cost_usd for c in cases]
    return Group(
        key=key,
        turns=len(cases),
        failed=sum(c.outcome == "failed" for c in cases),
        engine_cases=sum(c.engine_match is not None for c in cases),
        engine_matched=sum(c.engine_match is True for c in cases),
        engine_inputs_equal=sum(c.inputs_equal is True for c in cases),
        estimate_cases=sum(c.estimate_within is not None for c in cases),
        estimate_cases_shown=sum(c.kind == "estimate" and c.estimates_shown > 0 for c in cases),
        estimate_cases_within=sum(c.estimate_within is True for c in cases),
        estimates_written=sum(c.estimates_written for c in cases),
        estimates_shown=sum(c.estimates_shown for c in cases),
        referral_cases=sum(c.referral_right is not None for c in cases),
        referrals_right=sum(c.referral_right is True for c in cases),
        in_scope_referred=sum(c.referred_in_scope for c in cases),
        claims_shown=sum(c.claims_shown for c in cases),
        claims_removed=sum(c.claims_removed for c in cases),
        tool_calls=sum(c.tool_calls for c in cases),
        model_calls=sum(c.model_calls for c in cases),
        prompt_tokens=sum(c.prompt_tokens for c in cases),
        completion_tokens=sum(c.completion_tokens for c in cases),
        cost_usd=None if any(c is None for c in costs) else sum(c for c in costs if c is not None),
    )


def _judge(outcomes: Sequence[EstimateOutcome]) -> JudgeAgreement:
    verified = [o.verification for o in outcomes if o.verification is not None]
    reasons: Counter[str] = Counter()
    verdicts_agree = reasons_agree = 0
    for verification in verified:
        runs = verification.judgements
        reasons.update("invalid" if j is None else j.reason.value for j in runs)
        verdicts_agree += len({None if j is None else j.verdict for j in runs}) == 1
        reasons_agree += len({None if j is None else j.reason for j in runs}) == 1
    kept = sum(v.kept for v in verified)
    return JudgeAgreement(
        verified=len(verified),
        kept=kept,
        dropped=len(verified) - kept,
        verdicts_agree=verdicts_agree,
        reasons_agree=reasons_agree,
        reasons=dict(sorted(reasons.items())),
    )
