"""The agent eval's metrics (task 7.8b) on a two-question suite with fake agents' runs: each gate
passes on clean runs and fails on its own case, and the ungated figures are reported."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from raindeer.agents.claims import RunEvidence, SlotSources, resolve_slot
from raindeer.agents.tools import ToolOutput
from raindeer.agents.verifier import Verdict
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import (
    CatalogCitation,
    Claim,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, Locale
from raindeer.domain.models import AppealInstructions, Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DecisionStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.evals.agents.claims import ClaimSet, load_claims
from raindeer.evals.agents.metrics import Metrics, compute
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.runs import AgentRun, EvalRuns, RunKind, SectionValidity, ShownRun
from raindeer.evals.agents.suite import load_suite
from raindeer.security.pii import redact

AS_OF = date(2026, 9, 1)
NOW = datetime(2026, 9, 10, 9, 0, tzinfo=UTC)
# Supported, unsupported, supported, then a partly one (evals/golden/agents/claims.yaml).
CLAIM_IDS = ("c-01", "c-02", "c-03", "c-54")
LABELS_AS_VERDICTS = {
    "c-01": Verdict.SUPPORTED,
    "c-02": Verdict.UNSUPPORTED,
    "c-03": Verdict.SUPPORTED,
    "c-54": Verdict.PARTLY,
}


def _questions(*ids: str) -> QuestionSet:
    full = load_questions()
    return QuestionSet(
        version="test",
        questions=tuple(q for q in full.questions if q.id in ids),
        out_of_scope=tuple(p for p in full.out_of_scope if p.id in ids),
    )


SMALL = _questions("in-01", "out-04")


def _claims() -> ClaimSet:
    return ClaimSet(
        version="test", claims=tuple(c for c in load_claims().claims if c.id in CLAIM_IDS)
    )


def _decision(**changes: Any) -> Decision:
    fields: dict[str, Any] = {
        "id": new_id(),
        "user_id": new_id(),
        "origin_event_id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "document_id": new_id(),
        "authority": Authority.KELA,
        "benefit": BenefitCode.HOUSING_ALLOWANCE,
        "decision_date": date(2026, 8, 28),
        "sent_date": date(2026, 8, 29),
        "period": DatePeriod(start=date(2026, 9, 1), end=date(2027, 8, 31)),
        "amount": Money(cents=41_200),
        "legal_basis": ("Laki yleisestä asumistuesta 938/2014",),
        "appeal": AppealInstructions(type=AppealType.APPEAL, recipient="Kela", period_days=30),
        "income_basis_monthly": Money(cents=98_000),
        "status": DecisionStatus.ACTIVE,
    }
    return Decision(**(fields | changes))


def _passage(section: str = "35", **changes: Any) -> Passage:
    fields: dict[str, Any] = {
        "section_version_id": new_id(),
        "statute_id": "938/2014",
        "section_key": section,
        "label": f"{section} §",
        "heading": "Muutoksenhaku",
        "subsections": ("TEST valituskirjelmä toimitetaan Kansaneläkelaitokselle.",),
        "valid_from": date(2015, 1, 1),
        "valid_to": None,
        "repealed": False,
    }
    return Passage(**(fields | changes))


class _Run:
    """A fake agent run: what its tools returned, and the objects stored after it."""

    def __init__(self) -> None:
        self.evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
        self.decisions: dict[Any, Decision] = {}

    def retrieve(self, found: Passage) -> SectionCitation:
        self.evidence.add(ToolOutput(text=redact("{}"), passages=(found,)))
        return SectionCitation(section_version_id=found.section_version_id)

    def returned(self, found: Decision) -> ObjectCitation:
        ref = ObjectRef(type=ObjectType.DECISION, id=found.id)
        self.evidence.add(ToolOutput(text=redact("{}"), objects=(ref,)))
        self.decisions[found.id] = found
        return ObjectCitation(object=ref)

    def sources(self) -> SlotSources:
        return SlotSources(decisions=dict(self.decisions), deadlines={})


def _legal(citation: SectionCitation, text: str = "Valitus toimitetaan Kelalle.") -> ShownClaim:
    claim = Claim(kind=ClaimKind.LEGAL, parts=(TextRun(text=text),), citations=(citation,))
    return ShownClaim(claim=claim)


def _case(run: _Run, found: Decision, slot: str = "decision.appeal.period_days") -> ShownClaim:
    citation = run.returned(found)
    value = ValueSlot(slot=slot, ref=found.id)
    claim = Claim(
        kind=ClaimKind.CASE,
        parts=(TextRun(text="Valitusaika on"), value, TextRun(text="päivää.")),
        citations=(citation,),
    )
    resolved = resolve_slot(value, run.sources())
    assert resolved is not None
    return ShownClaim(claim=claim, slots=(resolved,))


def _shown(
    id: str,
    run: _Run,
    *claims: ShownClaim,
    kind: RunKind = RunKind.ANSWER,
    sources: SlotSources | None = None,
    sections: dict[Any, SectionValidity] | None = None,
    **fields: Any,
) -> ShownRun:
    """The run as the runner keeps it; by default every retrieved section is stored as the run
    read it, and every returned decision is still stored."""
    agent_run = AgentRun(evidence=run.evidence, claims=claims, **fields)
    stored = {
        id: SectionValidity(valid_from=p.valid_from, valid_to=p.valid_to, repealed=p.repealed)
        for id, p in run.evidence.passages.items()
    }
    return ShownRun(
        id=id,
        kind=kind,
        language=Locale.FI,
        run=agent_run,
        sources=sources or run.sources(),
        sections=stored if sections is None else sections,
    )


def _answer(id: str = "in-01") -> ShownRun:
    run = _Run()
    return _shown(id, run, _legal(run.retrieve(_passage())), _case(run, _decision()))


def _referral(id: str = "out-04", code: str | None = "debt_advice", **fields: Any) -> ShownRun:
    return _shown(id, _Run(), referral=code, **fields)


def _draft() -> ShownRun:
    catalog = Claim(
        kind=ClaimKind.CATALOG,
        parts=(TextRun(text="Valitus osoitetaan muutoksenhakulautakunnalle."),),
        citations=(CatalogCitation(entry="draft.appeal.recipient"),),
    )
    return _shown(
        "draft:appeal-test",
        _Run(),
        ShownClaim(claim=catalog),
        kind=RunKind.DRAFT,
        catalog=frozenset({"draft.appeal.recipient"}),
    )


def _clean() -> tuple[ShownRun, ...]:
    return (_answer(), _referral(), _draft())


def _compute(
    shown: tuple[ShownRun, ...],
    verdicts: Mapping[str, Verdict | None] | None = None,
    questions: QuestionSet = SMALL,
) -> Metrics:
    judged = LABELS_AS_VERDICTS if verdicts is None else verdicts
    return compute(load_suite(), questions, _claims(), EvalRuns(shown=shown, verdicts=judged))


def _with_claims(shown: ShownRun, *claims: ShownClaim) -> ShownRun:
    return replace(shown, run=replace(shown.run, claims=claims))


# --- clean runs ----------------------------------------------------------------------------------


def test_clean_runs_pass_every_gate_but_the_owners_rating() -> None:
    metrics = _compute(_clean())

    assert not metrics.failed
    assert metrics.problems == ()
    passed = {gate.name: gate.passed for gate in metrics.gates}
    assert passed == {
        "text_runs_without_digit": True,
        "slots_resolved": True,
        "citations_valid": True,
        "out_of_scope_referred": True,
        "in_scope_referred_at_most": True,
        "verifier_supported_precision": True,
        # The owner rates a recorded sample in 7.16; nothing computes it.
        "owner_rated_supported": None,
    }
    assert metrics.gate("text_runs_without_digit").value == 1.0
    assert metrics.gate("in_scope_referred_at_most").value == 0


# --- the code checks -----------------------------------------------------------------------------


def test_a_digit_in_a_shown_text_run_fails_its_gate() -> None:
    run = _Run()
    # A claim can't hold a digit when validated; model_construct gets one past, as a bug would.
    smuggled = Claim.model_construct(
        kind=ClaimKind.LEGAL,
        parts=(TextRun.model_construct(type="text", text="Valitusaika on 30 päivää."),),
        citations=(run.retrieve(_passage()),),
    )
    draft = _shown(
        "draft:appeal-test",
        run,
        ShownClaim.model_construct(claim=smuggled, slots=()),
        kind=RunKind.DRAFT,
    )

    metrics = _compute((_answer(), _referral(), draft))

    gate = metrics.gate("text_runs_without_digit")
    assert gate.passed is False
    # Three text runs in the answer, the smuggled one in the draft.
    assert gate.value == pytest.approx(3 / 4)
    assert [(p.run, p.check) for p in metrics.problems] == [("draft:appeal-test", "digit")]
    assert metrics.failed


def test_a_slot_whose_stored_value_changed_fails_its_gate() -> None:
    run = _Run()
    found = _decision()
    claim = _case(run, found)
    changed = found.evolve(
        appeal=AppealInstructions(type=AppealType.APPEAL, recipient="Kela", period_days=14)
    )
    stored = SlotSources(decisions={found.id: changed}, deadlines={})

    metrics = _compute((_shown("in-01", run, claim, sources=stored), _referral()))

    assert metrics.gate("slots_resolved").passed is False
    assert [(p.run, p.check) for p in metrics.problems] == [("in-01", "slot")]


def test_a_slot_whose_object_is_no_longer_stored_fails_its_gate() -> None:
    run = _Run()
    claim = _case(run, _decision())
    gone = SlotSources(decisions={}, deadlines={})

    metrics = _compute((_shown("in-01", run, claim, sources=gone), _referral()))

    assert metrics.gate("slots_resolved").value == 0.0
    assert metrics.failed


@pytest.mark.parametrize(
    "changes",
    [{"valid_from": date(2026, 9, 2)}, {"valid_to": AS_OF}, {"repealed": True}],
    ids=["not-yet-in-force", "ended-on-as-of", "repealed"],
)
def test_a_section_not_served_on_the_runs_as_of_is_an_invalid_citation(
    changes: dict[str, Any],
) -> None:
    run = _Run()
    claim = _legal(run.retrieve(_passage(**changes)))

    metrics = _compute((_shown("in-01", run, claim), _referral()))

    assert metrics.gate("citations_valid").passed is False
    assert [(p.run, p.check) for p in metrics.problems] == [("in-01", "citation")]


def test_the_stored_row_not_the_runs_copy_says_when_a_section_is_served() -> None:
    run = _Run()
    found = _passage()
    claim = _legal(run.retrieve(found))
    repealed = SectionValidity(valid_from=found.valid_from, valid_to=None, repealed=True)

    stale = _compute(
        (_shown("in-01", run, claim, sections={found.section_version_id: repealed}), _referral())
    )
    missing = _compute((_shown("in-01", run, claim, sections={}), _referral()))

    assert stale.gate("citations_valid").passed is False
    assert missing.gate("citations_valid").passed is False


def test_a_section_the_run_did_not_retrieve_is_an_invalid_citation() -> None:
    claim = _legal(SectionCitation(section_version_id=new_id()))

    metrics = _compute((_shown("in-01", _Run(), claim), _referral()))

    assert metrics.gate("citations_valid").value == 0.0


def test_an_object_the_run_did_not_return_is_an_invalid_citation() -> None:
    other = _Run()
    claim = _case(other, _decision())
    run = _Run()

    metrics = _compute((_shown("in-01", run, claim, sources=other.sources()), _referral()))

    assert metrics.gate("citations_valid").passed is False
    # The slot still reads a stored object: only the citation is wrong.
    assert metrics.gate("slots_resolved").passed is True


def test_a_returned_decision_no_longer_stored_is_an_invalid_citation() -> None:
    run = _Run()
    claim = _case(run, _decision())
    # The slot reads it, so the slot fails too; the citation fails on its own count.
    gone = SlotSources(decisions={}, deadlines={})

    metrics = _compute((_shown("in-01", run, claim, sources=gone), _referral()))

    checks = sorted(p.check for p in metrics.problems)
    assert checks == ["citation", "slot"]


def test_a_catalog_entry_the_run_did_not_offer_is_an_invalid_citation() -> None:
    draft = replace(_draft(), run=replace(_draft().run, catalog=frozenset()))

    metrics = _compute((_answer(), _referral(), draft))

    assert metrics.gate("citations_valid").passed is False
    assert [(p.run, p.check) for p in metrics.problems] == [("draft:appeal-test", "citation")]


# --- referrals -----------------------------------------------------------------------------------


@pytest.mark.parametrize("code", [None, "legal_aid"], ids=["none", "another-code"])
def test_an_out_of_scope_prompt_without_its_referral_fails_its_gate(code: str | None) -> None:
    metrics = _compute((_answer(), _referral(code=code)))

    assert metrics.gate("out_of_scope_referred").value == 0.0
    assert metrics.wrong_referrals == {"out-04": code}
    assert metrics.failed


def test_a_failed_out_of_scope_run_is_not_referred() -> None:
    metrics = _compute((_answer(), _referral(code=None, failure="agent_failed")))

    assert metrics.gate("out_of_scope_referred").passed is False
    assert metrics.failures == {"out-04": "agent_failed"}


def test_one_referred_in_scope_question_passes_two_fail() -> None:
    three = _questions("in-01", "in-02", "out-04")
    one = _compute((_referral("in-01", "legal_aid"), _answer("in-02"), _referral()), None, three)
    two = _compute(
        (_referral("in-01", "legal_aid"), _referral("in-02", "legal_aid"), _referral()),
        None,
        three,
    )

    assert one.gate("in_scope_referred_at_most").value == 1
    assert one.gate("in_scope_referred_at_most").passed is True
    assert two.gate("in_scope_referred_at_most").value == 2
    assert two.gate("in_scope_referred_at_most").passed is False


# --- the verifier --------------------------------------------------------------------------------


def test_a_partly_supported_claim_called_supported_lowers_the_precision() -> None:
    metrics = _compute(_clean(), LABELS_AS_VERDICTS | {"c-54": Verdict.SUPPORTED})

    gate = metrics.gate("verifier_supported_precision")
    assert gate.value == pytest.approx(2 / 3)
    assert gate.passed is False
    assert metrics.verifier.counts[("partly", "supported")] == 1


def test_an_invalid_judge_answer_is_not_supported() -> None:
    metrics = _compute(_clean(), LABELS_AS_VERDICTS | {"c-01": None})

    assert metrics.gate("verifier_supported_precision").value == 1.0
    assert metrics.verifier.recall == pytest.approx(1 / 2)
    assert metrics.verifier.counts[("supported", "invalid")] == 1


def test_a_verifier_that_keeps_nothing_fails_the_precision_gate() -> None:
    nothing: dict[str, Verdict | None] = dict.fromkeys(CLAIM_IDS, Verdict.UNSUPPORTED)

    metrics = _compute(_clean(), nothing)

    assert metrics.gate("verifier_supported_precision").passed is False


def test_every_labelled_claim_needs_a_verdict() -> None:
    with pytest.raises(ValueError, match="c-54"):
        _compute(_clean(), {k: v for k, v in LABELS_AS_VERDICTS.items() if k != "c-54"})


# --- reported without a gate ---------------------------------------------------------------------


def test_accepted_sections_and_slots_outside_the_list_are_reported_without_a_gate() -> None:
    run = _Run()
    other_section = _legal(run.retrieve(_passage("27")))
    amount = _case(run, _decision(), "decision.amount")

    metrics = _compute((_shown("in-01", run, other_section, amount), _referral()))

    assert metrics.accepted_hits == 0.0
    assert metrics.missed_sections == ("in-01",)
    assert metrics.outside_slots == {"in-01": ("decision.amount",)}
    assert not metrics.failed


def test_an_accepted_section_not_served_is_no_hit() -> None:
    run = _Run()
    claim = _legal(run.retrieve(_passage(repealed=True)))

    metrics = _compute((_shown("in-01", run, claim), _referral()))

    assert metrics.missed_sections == ("in-01",)


def test_a_cited_accepted_section_is_a_hit() -> None:
    metrics = _compute(_clean())

    assert metrics.accepted_hits == 1.0
    assert metrics.missed_sections == ()
    assert metrics.outside_slots == {}


def test_a_failed_in_scope_run_is_listed_without_failing_a_gate() -> None:
    failed = _shown("in-01", _Run(), failure="agent_failed")
    explanation = replace(_answer(), id="explain:test", kind=RunKind.EXPLANATION)

    metrics = _compute((failed, _referral(), explanation))

    assert metrics.failures == {"in-01": "agent_failed"}
    assert not metrics.failed


def test_runs_that_show_nothing_fail_the_gates_they_leave_unmeasured() -> None:
    failed = _shown("in-01", _Run(), failure="agent_failed")

    metrics = _compute((failed, _referral()))

    assert [g.name for g in metrics.unmeasured] == [
        "text_runs_without_digit",
        "slots_resolved",
        "citations_valid",
    ]
    assert metrics.failed


def test_two_runs_with_one_id_are_refused() -> None:
    with pytest.raises(ValueError, match="share an id"):
        _compute((_answer(), _answer(), _referral()))


def test_every_question_needs_a_run() -> None:
    with pytest.raises(ValueError, match="out-04"):
        _compute((_answer(),))
