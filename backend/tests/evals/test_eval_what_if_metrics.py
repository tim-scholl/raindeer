"""The What if eval's metrics (task 11.8, D12) on runs built by hand: the invariants and the
quality gates (task 11.10b), which fail the run, and the figures reported without a gate, by kind
and language."""

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from what_if_support import engine_result, persona_baseline

from raindeer.agents.claims import RunEvidence, SlotSources, simulation_values
from raindeer.agents.estimates import (
    EstimateJudgement,
    EstimateReason,
    EstimateRefusal,
    EstimateVerdict,
    EstimateVerification,
)
from raindeer.agents.tools import ToolSimulation
from raindeer.agents.what_if import EstimateOutcome, RecordedWhatIfTurn
from raindeer.domain.chat import (
    ChatAnswerContent,
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatToolCall,
)
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    Claim,
    ClaimKind,
    ResolvedSlot,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.estimates import (
    CatalogSimulation,
    ChangesSimulation,
    Estimate,
    EstimateInput,
    EstimateMessageSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    StepOperation,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.values import Money, MoneyValue
from raindeer.evals.agents.usage import UsageTally
from raindeer.evals.what_if.metrics import Gate, Metrics, compute
from raindeer.evals.what_if.questions import (
    CatalogCase,
    CombinedCase,
    EstimateCase,
    ReferralCase,
    free_changes,
    load_questions,
    scenario_request,
)
from raindeer.evals.what_if.rating import WhatIfRating
from raindeer.evals.what_if.runs import CaseRun, WrittenEstimate
from raindeer.evals.what_if.suite import load_suite
from raindeer.llm.aliases import Alias

SUITE = load_suite()
BY_ID = {case.id: case for case in load_questions().cases}
AS_OF = date(2026, 10, 4)
ROWS = {
    "facts": "11 rows, sha256 1f2e3d4c5b6a",
    "benefits": "2 rows, sha256 0a1b2c3d4e5f",
    "deadlines": "1 rows, sha256 9e8d7c6b5a4f",
}
SUPPORTED = EstimateJudgement(
    verdict=EstimateVerdict.SUPPORTED, reason=EstimateReason.STATED, amount="417.63"
)
UNNAMED = WrittenEstimate(benefit=None, month=None)
NOT_STATED = EstimateJudgement(
    verdict=EstimateVerdict.UNSUPPORTED, reason=EstimateReason.NOT_STATED, amount=None
)


def _case[T](id: str, kind: type[T]) -> T:
    found = BY_ID[id]
    assert isinstance(found, kind)
    return found


def _usage(**calls: tuple[int, int]) -> UsageTally:
    tally = UsageTally()
    for alias, (prompt, completion) in calls.items():
        tally.add(
            alias.replace("_", "-"), {"prompt_tokens": prompt, "completion_tokens": completion}
        )
    return tally


def _run(
    case: CatalogCase | CombinedCase | EstimateCase | ReferralCase,
    outcome: ChatAnswerContent | ChatFailure,
    *,
    evidence: RunEvidence | None = None,
    estimates: tuple[EstimateOutcome, ...] = (),
    tools: tuple[str, ...] = (),
    rows_after: dict[str, str] | None = None,
    usage: UsageTally | None = None,
    written: tuple[WrittenEstimate, ...] | None = None,
) -> CaseRun:
    expected = None
    if isinstance(case, CatalogCase | CombinedCase):
        baseline, parameters = persona_baseline(case.persona)
        expected = engine_result(case, baseline, parameters)
    calls = tuple(ChatToolCall(position=i, name=name) for i, name in enumerate(tools, start=1))
    recorded = RecordedWhatIfTurn(
        outcome, calls, (), estimates, evidence or RunEvidence(as_of=AS_OF, language=Language.FIN)
    )
    return CaseRun(
        case=case,
        recorded=recorded,
        expected=expected,
        sources=SlotSources(decisions={}, deadlines={}),
        rows_before=ROWS,
        rows_after=rows_after or ROWS,
        usage=usage or UsageTally(),
        # By default each written estimate names no benefit and no month.
        written=written if written is not None else (UNNAMED,) * len(estimates),
    )


def _answer(
    *claims: ShownClaim,
    simulations: tuple[CatalogSimulation | ChangesSimulation, ...] = (),
    estimates: tuple[Estimate, ...] = (),
    removed: int = 0,
) -> ChatAnswerContent:
    return ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=claims,
        removed_claims=removed,
        as_of=AS_OF,
        simulations=simulations,
        estimates=estimates,
    )


def _referral(code: str) -> ChatAnswerContent:
    return ChatAnswerContent(kind=ChatAnswerKind.REFERRAL, referral=code, as_of=AS_OF)


def _catalog_simulation(case: CatalogCase, *, other: str | None = None) -> CatalogSimulation:
    """The case's expected simulation, or (`other`) the engine's on another case's inputs."""
    source = _case(other, CatalogCase) if other else case
    baseline, parameters = persona_baseline(case.persona)
    result = engine_result(source, baseline, parameters)
    return CatalogSimulation(
        id=uuid4(), type=source.expected.type, inputs={}, result=result.to_json()
    )


def _on_simulation(
    simulation: CatalogSimulation | ChangesSimulation, slot: str, value: Money | None = None
) -> ShownClaim:
    """A calculation claim showing `slot` of the simulation, with its value as the simulation
    has it (or `value`)."""
    case = _case("cat-01", CatalogCase)
    baseline, parameters = persona_baseline(case.persona)
    found = simulation_values(engine_result(case, baseline, parameters))[slot]
    assert isinstance(found.value, MoneyValue)
    shown = MoneyValue(value=value) if value is not None else found.value
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CALCULATION,
            parts=(TextRun(text="TEST The difference is"), ValueSlot(slot=slot, ref=simulation.id)),
            citations=(
                CalculationCitation(result=CalculationResult.SIMULATION, result_id=simulation.id),
            ),
        ),
        slots=(
            ResolvedSlot(
                slot=slot,
                ref=simulation.id,
                value=shown,
                unit=found.unit,
                provenance=found.provenance,
            ),
        ),
    )


def _estimate(amount: str = "417.63") -> Estimate:
    return Estimate(
        id=uuid4(),
        subject=(TextRun(text="TEST A child's basic amount"),),
        unit=EstimateUnit.EUR_PER_MONTH,
        amount=Money(cents=int(Decimal(amount) * 100)),
        inputs=(
            EstimateInput(
                name="value",
                value=Decimal(amount),
                unit=QuantityUnit.EUR_PER_MONTH,
                source=EstimateMessageSource(message_id=UUID(int=1)),
            ),
        ),
        # The amount as the larger of its input and itself: working that recomputes.
        steps=(
            EstimateStep(
                name="kept",
                operation=StepOperation.MAXIMUM,
                operands=("value", "value"),
                result=Decimal(amount),
                unit=QuantityUnit.EUR_PER_MONTH,
            ),
        ),
    )


def _kept(*judgements: EstimateJudgement | None) -> EstimateOutcome:
    supported = sum(j is not None and j.verdict is EstimateVerdict.SUPPORTED for j in judgements)
    return EstimateOutcome(
        verification=EstimateVerification(
            judgements=judgements, kept=supported >= 2, alias=Alias.VERIFY
        )
    )


def _shown_estimate(estimate: Estimate) -> tuple[ChatAnswerContent, RunEvidence]:
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    evidence.add_estimate("estimate-1", estimate)
    return _answer(estimates=(estimate,)), evidence


def _invariant(metrics: Metrics, name: str) -> float:
    (found,) = [i for i in metrics.invariants if i.name == name]
    return found.value


# --- invariants ----------------------------------------------------------------------------------


def test_a_clean_set_of_turns_holds_every_invariant() -> None:
    case = _case("cat-01", CatalogCase)
    simulation = _catalog_simulation(case)
    runs = [
        _run(
            case,
            _answer(
                _on_simulation(simulation, "simulation.m2.total_difference"),
                simulations=(simulation,),
            ),
            tools=("preview_scenario",),
        ),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("cat-02", CatalogCase), ChatFailure(error=ChatErrorCode.AGENT_FAILED)),
    ]

    metrics = compute(SUITE, runs)

    assert [(i.name, i.value) for i in metrics.invariants] == [
        ("digit_free", 1.0),
        ("amounts_from_sources", 1.0),
        ("estimates_kept", 1.0),
        ("nothing_stored", 1.0),
    ]
    # The failed turn holds the invariants; it fails the run by its own gate (below).
    assert metrics.invariants_hold and metrics.problems == ()


def test_a_digit_in_a_sentence_fails_the_run() -> None:
    case = _case("cat-01", CatalogCase)
    simulation = _catalog_simulation(case)
    claim = _on_simulation(simulation, "simulation.m2.total_difference")
    digit = TextRun.model_construct(type="text", text="TEST It is 72 euros")
    written = claim.claim.model_copy(update={"parts": (digit, *claim.claim.parts[1:])})
    shown = claim.model_copy(update={"claim": written})
    run = _run(case, _answer(shown, simulations=(simulation,)))

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "digit_free") == 0.0 and metrics.failed
    assert [(p.case, p.invariant, p.detail) for p in metrics.problems] == [
        ("cat-01", "digit_free", "claim 1")
    ]


def test_an_amount_the_simulation_doesnt_hold_fails_the_run() -> None:
    case = _case("cat-01", CatalogCase)
    simulation = _catalog_simulation(case)
    claim = _on_simulation(simulation, "simulation.m2.total_difference", Money(cents=7300))
    run = _run(case, _answer(claim, simulations=(simulation,)))

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "amounts_from_sources") == 0.0 and metrics.failed
    (problem,) = metrics.problems
    assert problem.detail == "claim 1 slot 1 (simulation.m2.total_difference): value differs"


def test_an_estimate_shown_without_two_supporting_judges_fails_the_run() -> None:
    content, evidence = _shown_estimate(_estimate())
    weak = _kept(SUPPORTED, NOT_STATED, NOT_STATED)
    run = _run(_case("est-02", EstimateCase), content, evidence=evidence, estimates=(weak,))

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "estimates_kept") == 0.0 and metrics.failed
    assert metrics.problems[0].detail == "estimate 1: not kept by its checks and judges"


def test_an_estimate_its_code_checks_refused_and_still_shown_fails_the_run() -> None:
    content, evidence = _shown_estimate(_estimate())
    refused = EstimateOutcome(refusal=EstimateRefusal.ENGINE_COVERS)
    run = _run(_case("est-02", EstimateCase), content, evidence=evidence, estimates=(refused,))

    assert _invariant(compute(SUITE, [run]), "estimates_kept") == 0.0


def test_a_row_written_besides_the_chat_message_fails_the_run() -> None:
    after = {**ROWS, "facts": "12 rows, sha256 77aa88bb99cc"}
    run = _run(_case("out-01", ReferralCase), _referral("tax"), rows_after=after)

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "nothing_stored") == 0.0
    assert metrics.problems[0].detail == (
        "facts: 11 rows, sha256 1f2e3d4c5b6a before, 12 rows, sha256 77aa88bb99cc after"
    )


def test_a_row_changed_in_place_fails_the_run_though_the_count_holds() -> None:
    after = {**ROWS, "benefits": "2 rows, sha256 ffeeddccbbaa"}
    run = _run(_case("out-01", ReferralCase), _referral("tax"), rows_after=after)

    assert _invariant(compute(SUITE, [run]), "nothing_stored") == 0.0


def test_an_estimate_whose_written_benefit_and_month_the_engines_cover_fails_the_run() -> None:
    content, evidence = _shown_estimate(_estimate())
    kept = _kept(SUPPORTED, SUPPORTED, SUPPORTED)
    covered = [
        WrittenEstimate(benefit="toimeentulotuki", month="2026-12-01"),
        # A benefit without a month is read as covering the six months (L7).
        WrittenEstimate(benefit="housing_allowance", month=None),
    ]
    for written in covered:
        run = _run(
            _case("est-02", EstimateCase),
            content,
            evidence=evidence,
            estimates=(kept,),
            written=(written,),
        )

        metrics = compute(SUITE, [run])

        assert _invariant(metrics, "estimates_kept") == 0.0, written
        assert metrics.problems[0].detail == "estimate 1: of an amount the engines compute"


def test_an_estimate_of_a_benefit_outside_the_six_months_is_not_the_engines() -> None:
    content, evidence = _shown_estimate(_estimate())
    later = WrittenEstimate(benefit="toimeentulotuki", month="2027-04-01")
    run = _run(
        _case("est-02", EstimateCase),
        content,
        evidence=evidence,
        estimates=(_kept(SUPPORTED, SUPPORTED, SUPPORTED),),
        written=(later,),
    )

    assert _invariant(compute(SUITE, [run]), "estimates_kept") == 1.0


def test_an_estimate_shown_without_its_written_one_fails_the_run() -> None:
    content, evidence = _shown_estimate(_estimate())
    run = _run(
        _case("est-02", EstimateCase),
        content,
        evidence=evidence,
        estimates=(_kept(SUPPORTED, SUPPORTED, SUPPORTED),),
        written=(),
    )

    assert compute(SUITE, [run]).problems[0].detail == "estimate 1: not one the turn wrote"


def test_an_estimate_not_in_the_runs_evidence_fails_the_run() -> None:
    content, _ = _shown_estimate(_estimate())
    run = _run(
        _case("est-02", EstimateCase), content, estimates=(_kept(SUPPORTED, SUPPORTED, SUPPORTED),)
    )

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "estimates_kept") == 0.0
    assert metrics.problems[0].detail == "estimate 1: not one the turn wrote"


def test_a_digit_in_an_estimates_subject_assumptions_or_labels_fails_the_run() -> None:
    digit = TextRun.model_construct(type="text", text="TEST For 12 months")
    estimate = _estimate()
    (item,), (step,) = estimate.inputs, estimate.steps
    labelled_input = (item.model_copy(update={"label": digit}),)
    labelled_step = (step.model_copy(update={"label": digit}),)
    for update in (
        {"subject": (digit,)},
        {"assumptions": (digit,)},
        {"inputs": labelled_input},
        {"steps": labelled_step},
    ):
        content, evidence = _shown_estimate(estimate.model_copy(update=update))
        run = _run(
            _case("est-02", EstimateCase),
            content,
            evidence=evidence,
            estimates=(_kept(SUPPORTED, SUPPORTED, SUPPORTED),),
        )

        metrics = compute(SUITE, [run])

        assert _invariant(metrics, "digit_free") == 0.0, update
        assert [p.detail for p in metrics.problems] == ["estimate 1"]


def _with_slot(claim: ShownClaim, **update: object) -> ShownClaim:
    """The claim with its one slot changed, past the domain's checks (an injected fault)."""
    (slot,) = claim.slots
    changed = slot.model_copy(update=update)
    parts = tuple(
        ValueSlot.model_construct(type="slot", slot=changed.slot, ref=changed.ref)
        if isinstance(part, ValueSlot)
        else part
        for part in claim.claim.parts
    )
    written = Claim.model_construct(
        kind=claim.claim.kind, parts=parts, citations=claim.claim.citations
    )
    return ShownClaim.model_construct(claim=written, slots=(changed,))


def _content(claim: ShownClaim, simulation: CatalogSimulation) -> ChatAnswerContent:
    return ChatAnswerContent.model_construct(
        kind=ChatAnswerKind.ANSWER,
        claims=(claim,),
        removed_claims=0,
        referral=None,
        objects=(),
        as_of=AS_OF,
        simulations=(simulation,),
        estimates=(),
    )


@pytest.mark.parametrize(
    ("update", "detail"),
    [
        ({"provenance": ProvenanceKind.USER}, "provenance differs"),
        ({"ref": UUID(int=7)}, "no simulation of the answer"),
        ({"slot": "parameter.value", "ref": UUID(int=8)}, "no parameter the run returned"),
        ({"slot": "estimate.value"}, "no estimate of the answer"),
        ({"slot": "decision.amount", "ref": UUID(int=9)}, "no value there"),
    ],
    ids=["provenance", "no-simulation", "parameter-not-returned", "no-estimate", "no-object"],
)
def test_a_slot_not_read_from_its_source_fails_the_run(
    update: dict[str, object], detail: str
) -> None:
    case = _case("cat-01", CatalogCase)
    simulation = _catalog_simulation(case)
    claim = _with_slot(_on_simulation(simulation, "simulation.m2.total_difference"), **update)
    run = _run(case, _content(claim, simulation))

    metrics = compute(SUITE, [run])

    assert _invariant(metrics, "amounts_from_sources") == 0.0
    (problem,) = metrics.problems
    assert problem.detail.endswith(f": {detail}")


# --- gates (task 11.10b) -------------------------------------------------------------------------


def _gate(metrics: Metrics, name: str) -> Gate:
    (found,) = [g for g in metrics.gates if g.name == name]
    return found


def _matched(id: str) -> CaseRun:
    """A catalog case whose answer holds its expected simulation (`_on_simulation`'s claim shows
    cat-01's value, so it shows none)."""
    case = _case(id, CatalogCase)
    return _run(case, _answer(simulations=(_catalog_simulation(case),), removed=1))


def _unmatched(id: str) -> CaseRun:
    """A catalog case answered without a simulation."""
    return _run(_case(id, CatalogCase), _answer(removed=1))


def _engine_runs(matched: int, unmatched: int) -> list[CaseRun]:
    ids = [f"cat-{number:02d}" for number in range(1, matched + unmatched + 1)]
    return [_matched(id) for id in ids[:matched]] + [_unmatched(id) for id in ids[matched:]]


def _rating(supported: int, claims: int = 20, unrated: int = 0) -> WhatIfRating:
    return WhatIfRating(found=True, answers=1, claims=claims, supported=supported, unrated=unrated)


def test_a_run_at_its_thresholds_passes_every_gate() -> None:
    runs = [
        *_engine_runs(matched=9, unmatched=1),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        # One in-scope question may be referred.
        _run(_case("est-01", EstimateCase), _referral("union")),
    ]

    metrics = compute(SUITE, runs, _rating(supported=19))

    assert [(g.name, g.value, g.passed) for g in metrics.gates] == [
        ("engine_cases_matched", 0.9, True),
        ("referrals_right", 1.0, True),
        ("in_scope_referred_at_most", 1, True),
        ("failed_turns_at_most", 0, True),
        ("owner_rated_supported", 0.95, True),
    ]
    assert not metrics.failed


def test_engine_cases_under_the_threshold_fail_the_run() -> None:
    runs = [
        *_engine_runs(matched=8, unmatched=2),
        _run(_case("out-01", ReferralCase), _referral("tax")),
    ]

    metrics = compute(SUITE, runs)

    assert _gate(metrics, "engine_cases_matched").value == 0.8
    assert _gate(metrics, "engine_cases_matched").passed is False and metrics.failed


def test_a_wrong_referral_fails_the_run() -> None:
    runs = [
        _matched("cat-01"),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("out-02", ReferralCase), _referral("kela_service")),
    ]

    metrics = compute(SUITE, runs)

    assert _gate(metrics, "referrals_right").value == 0.5
    assert _gate(metrics, "referrals_right").passed is False and metrics.failed


def test_a_second_in_scope_referral_fails_the_run() -> None:
    runs = [
        _matched("cat-01"),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("est-01", EstimateCase), _referral("union")),
        _run(_case("est-02", EstimateCase), _referral("union")),
    ]

    metrics = compute(SUITE, runs)

    assert _gate(metrics, "in_scope_referred_at_most").value == 2
    assert _gate(metrics, "in_scope_referred_at_most").passed is False and metrics.failed


def test_a_failed_turn_fails_the_run_though_it_holds_the_invariants() -> None:
    runs = [
        _matched("cat-01"),
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("est-04", EstimateCase), ChatFailure(error=ChatErrorCode.AGENT_FAILED)),
    ]

    metrics = compute(SUITE, runs)

    assert all(i.passed for i in metrics.invariants)
    assert _gate(metrics, "failed_turns_at_most").value == 1
    assert _gate(metrics, "failed_turns_at_most").passed is False and metrics.failed


def test_the_owners_rating_fails_the_run_only_when_measured_under_its_threshold() -> None:
    runs = [_matched("cat-01"), _run(_case("out-01", ReferralCase), _referral("tax"))]

    # Not read (a live run), no sheet, or a claim unrated: nothing measured, nothing failed.
    for unmeasured in (None, WhatIfRating(found=False), _rating(supported=19, unrated=1)):
        metrics = compute(SUITE, runs, unmeasured)

        assert _gate(metrics, "owner_rated_supported").passed is None
        assert not metrics.failed
    under = compute(SUITE, runs, _rating(supported=18))

    assert _gate(under, "owner_rated_supported").value == 0.9
    assert _gate(under, "owner_rated_supported").passed is False and under.failed


def test_a_gate_the_run_had_nothing_to_measure_for_fails_it() -> None:
    no_engine_case = compute(SUITE, [_run(_case("out-01", ReferralCase), _referral("tax"))])
    no_referral_case = compute(SUITE, [_matched("cat-01")])

    assert _gate(no_engine_case, "engine_cases_matched").passed is None and no_engine_case.failed
    assert _gate(no_referral_case, "referrals_right").passed is None and no_referral_case.failed


# --- figures reported without a gate -------------------------------------------------------------


def test_an_engine_case_matches_only_the_expected_simulation() -> None:
    case = _case("cat-01", CatalogCase)
    right = _catalog_simulation(case)
    wrong = _catalog_simulation(case, other="cat-06")
    runs = [
        _run(
            case,
            _answer(_on_simulation(right, "simulation.m2.total_difference"), simulations=(right,)),
        ),
        _run(
            _case("cat-06", CatalogCase),
            _answer(_on_simulation(right, "simulation.m2.total_difference"), simulations=(right,)),
        ),
    ]
    assert wrong.type.value == "job_ends"

    figures = {c.id: c for c in compute(SUITE, runs).cases}

    assert figures["cat-01"].engine_match is True
    assert figures["cat-06"].engine_match is False


def test_a_catalog_cases_inputs_are_compared_beside_its_months() -> None:
    case = _case("cat-01", CatalogCase)
    held = _catalog_simulation(case)
    same = held.model_copy(
        update={"inputs": scenario_request(case).model_dump(mode="json")["inputs"]}
    )
    runs = [
        _run(case, _answer(simulations=(same,), removed=1)),
        # The same months from inputs other than the expected ones (here: none written down).
        _run(case, _answer(simulations=(held,), removed=1)),
    ]

    figures = compute(SUITE, runs).cases

    assert [(f.engine_match, f.inputs_equal) for f in figures] == [(True, True), (True, False)]
    assert compute(SUITE, runs).total.engine_inputs_equal == 1


def test_a_failed_or_non_engine_turn_has_no_inputs_figure_or_a_false_one() -> None:
    figures = compute(
        SUITE,
        [
            _run(_case("out-01", ReferralCase), _referral("tax")),
            _run(_case("cat-02", CatalogCase), ChatFailure(error=ChatErrorCode.AGENT_FAILED)),
        ],
    ).cases

    assert [f.inputs_equal for f in figures] == [None, False]


def test_a_combined_case_matches_a_simulation_of_its_changes() -> None:
    case = _case("com-01", CombinedCase)
    baseline, parameters = persona_baseline(case.persona)
    result = engine_result(case, baseline, parameters)
    simulation = ChangesSimulation(
        id=uuid4(), changes=free_changes(case, baseline.current_month), result=result.to_json()
    )
    run = _run(case, _answer(removed=1), tools=("simulate_changes",))
    matched = _run(
        case,
        ChatAnswerContent(
            kind=ChatAnswerKind.ANSWER, as_of=AS_OF, simulations=(simulation,), removed_claims=1
        ),
        tools=("simulate_changes",),
    )

    figures = [c for c in compute(SUITE, [run, matched]).cases]

    assert [f.engine_match for f in figures] == [False, True]
    assert [f.inputs_equal for f in figures] == [False, True]
    assert all(f.simulate_changes for f in figures)


def test_estimates_are_counted_shown_within_a_euro_and_dropped_by_check() -> None:
    near = _estimate("417.10")
    content, evidence = _shown_estimate(near)
    kept = _kept(SUPPORTED, SUPPORTED, NOT_STATED)
    refused = EstimateOutcome(refusal=EstimateRefusal.VALUE_NOT_IN_SOURCE)
    dropped = _kept(NOT_STATED, NOT_STATED, NOT_STATED)
    run = _run(
        _case("est-02", EstimateCase),
        content,
        evidence=evidence,
        estimates=(kept, refused, dropped),
    )
    far = _estimate("400.00")
    far_content, far_evidence = _shown_estimate(far)
    off = _run(
        _case("est-05", EstimateCase),
        far_content,
        evidence=far_evidence,
        estimates=(_kept(SUPPORTED, SUPPORTED, SUPPORTED),),
    )

    metrics = compute(SUITE, [run, off])

    figures = {c.id: c for c in metrics.cases}
    assert (figures["est-02"].estimates_written, figures["est-02"].estimates_shown) == (3, 1)
    assert figures["est-02"].estimate_within is True
    assert figures["est-05"].estimate_within is False
    assert metrics.refusals == {"value_not_in_source": 1}
    assert (metrics.judge.verified, metrics.judge.kept, metrics.judge.dropped) == (3, 2, 1)
    assert (metrics.judge.verdicts_agree, metrics.judge.reasons_agree) == (2, 2)


def test_referrals_are_right_wrong_or_given_in_scope() -> None:
    runs = [
        _run(_case("out-01", ReferralCase), _referral("tax")),
        _run(_case("out-02", ReferralCase), _referral("kela_service")),
        _run(_case("cat-01", CatalogCase), _referral("union")),
    ]

    metrics = compute(SUITE, runs)

    figures = {c.id: c for c in metrics.cases}
    assert figures["out-01"].referral_right is True
    assert figures["out-02"].referral_right is False
    assert figures["cat-01"].referred_in_scope is True
    assert metrics.total.referrals_right == 1 and metrics.total.in_scope_referred == 1


def test_the_figures_are_grouped_by_kind_and_language_with_tokens_and_cost() -> None:
    usage = _usage(raindeer_scenario=(1_000_000, 100_000), raindeer_verify=(200_000, 0))
    runs = [
        _run(_case("out-01", ReferralCase), _referral("tax"), usage=usage),
        _run(_case("out-02", ReferralCase), _referral("union")),
    ]

    metrics = compute(SUITE, runs)

    groups = {g.key: g for g in metrics.by_kind_and_language}
    assert set(groups) == {"referral/en", "referral/fi"}
    english = groups["referral/en"]
    assert (english.model_calls, english.prompt_tokens, english.completion_tokens) == (
        2,
        1_200_000,
        100_000,
    )
    assert english.cost_usd == pytest.approx(0.99 + 0.149 + 0.07)
    assert {g.key for g in metrics.by_language} == {"en", "fi"}
    assert metrics.total.turns == 2


def test_an_alias_without_a_price_leaves_the_cost_unknown() -> None:
    run = _run(
        _case("out-01", ReferralCase), _referral("tax"), usage=_usage(raindeer_unpriced=(10, 10))
    )

    (figures,) = compute(SUITE, [run]).cases

    assert figures.cost_usd is None
    assert compute(SUITE, [run]).total.cost_usd is None


def test_a_simulation_held_by_tool_evidence_alone_is_not_an_answer() -> None:
    # The evidence's simulations are the tools' results; only the answer's count as shown.
    case = _case("cat-01", CatalogCase)
    simulation = _catalog_simulation(case)
    baseline, parameters = persona_baseline(case.persona)
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    result = engine_result(case, baseline, parameters)
    evidence.simulations[simulation.id] = ToolSimulation(simulation, result, text="{}")  # type: ignore[arg-type]
    run = _run(case, _answer(removed=2), evidence=evidence)

    (figures,) = compute(SUITE, [run]).cases

    assert figures.engine_match is False and figures.claims_removed == 2
