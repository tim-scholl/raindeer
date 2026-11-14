"""The claims' code checks and the slot resolver (ADR-0024, task 7.11): each check refuses its
case, and every slot the agent eval allows resolves from a stored object with its provenance."""

from datetime import date
from typing import Any

import pytest
from claims_support import AS_OF, Run, checked, deadline, decision, passage, slot, text

from raindeer.agents.claims import (
    SLOT_READERS,
    ClaimRefusal,
    RunEvidence,
    SlotSources,
    resolve_slot,
)
from raindeer.agents.tools import ToolOutput
from raindeer.domain.claims import (
    CatalogCitation,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DecisionField
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus
from raindeer.domain.values import (
    DatePeriod,
    DateValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.evals.agents.refs import SLOT_NAMES
from raindeer.security.pii import redact

# --- citations -------------------------------------------------------------------------------


def test_a_legal_claim_cites_a_section_the_run_retrieved() -> None:
    run = Run()
    found = passage()
    handle = run.retrieve(found)
    result = checked(
        run.check({"kind": "legal", "parts": [text("TEST valitus.")], "cites": [handle]})
    )
    assert result.claim.kind is ClaimKind.LEGAL
    assert result.claim.parts == (TextRun(text="TEST valitus."),)
    assert result.claim.citations == (SectionCitation(section_version_id=found.section_version_id),)
    assert result.slots == ()


def test_a_cite_named_twice_is_cited_once() -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = checked(
        run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle, handle]})
    )
    assert len(result.claim.citations) == 1


@pytest.mark.parametrize("written", ["Kolmekymmentä 30 päivää.", "Arabic ٣ digit.", "Half ½."])
def test_a_digit_in_a_text_run_refuses_the_claim(written: str) -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = run.check({"kind": "legal", "parts": [text(written)], "cites": [handle]})
    assert result is ClaimRefusal.DIGIT


@pytest.mark.parametrize(
    "cite", ["ref-99", "938/2014 34 §", "0190d6a4-5c2e-7cc3-9a5e-2b8a1f0e4d11"]
)
def test_a_cite_no_tool_gave_out_is_an_unknown_reference(cite: str) -> None:
    run = Run()
    run.retrieve(passage())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [cite]})
    assert result is ClaimRefusal.UNKNOWN_REFERENCE


def test_a_legal_claim_citing_an_object_cites_no_retrieved_section() -> None:
    run = Run()
    handle = run.returned(decision())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_RETRIEVED


def test_a_handle_of_a_section_no_tool_returned_is_not_retrieved() -> None:
    # The handle exists (an id in some result), but no corpus tool returned the passage.
    run = Run()
    handle = run.handles.handle(new_id())
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_RETRIEVED


def test_a_section_in_force_from_as_of_is_served_until_its_end() -> None:
    # Validity is half-open (ADR-0020): from its first day, up to the day it ends.
    run = Run()
    handle = run.retrieve(passage(valid_from=AS_OF, valid_to=date(2026, 9, 2)))
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert not isinstance(result, ClaimRefusal)


@pytest.mark.parametrize(
    "changes",
    [
        {"valid_from": date(2026, 9, 2)},
        {"valid_to": date(2026, 9, 1)},
        {"repealed": True, "subsections": ()},
    ],
    ids=["not yet in force", "ended", "repealed"],
)
def test_a_section_not_served_on_as_of_refuses_the_claim(changes: dict[str, Any]) -> None:
    run = Run()
    handle = run.retrieve(passage(**changes))
    result = run.check({"kind": "legal", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.SECTION_NOT_SERVED


def test_a_case_claim_cites_an_object_a_tool_returned() -> None:
    run = Run()
    found = decision()
    handle = run.returned(found)
    result = checked(run.check({"kind": "case", "parts": [text("TEST.")], "cites": [handle]}))
    assert result.claim.citations == (
        ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=found.id)),
    )


def test_a_case_claim_citing_a_section_cites_no_returned_object() -> None:
    run = Run()
    handle = run.retrieve(passage())
    result = run.check({"kind": "case", "parts": [text("TEST.")], "cites": [handle]})
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


def test_a_catalog_claim_cites_a_known_entry() -> None:
    run = Run()
    result = checked(
        run.check({"kind": "catalog", "parts": [text("TEST.")], "cites": ["referral.legal_aid"]})
    )
    assert result.claim.citations == (CatalogCitation(entry="referral.legal_aid"),)


@pytest.mark.parametrize("entry", ["referral.tax_office", "not an entry", "ref-1"])
def test_a_catalog_entry_not_offered_refuses_the_claim(entry: str) -> None:
    run = Run()
    run.retrieve(passage())
    result = run.check({"kind": "catalog", "parts": [text("TEST.")], "cites": [entry]})
    assert result is ClaimRefusal.CATALOG_UNKNOWN


# --- slots -----------------------------------------------------------------------------------


def test_the_resolver_covers_every_slot_the_agent_eval_allows() -> None:
    assert set(SLOT_READERS) == SLOT_NAMES


EXPECTED = {
    "decision.amount": (MoneyValue(value=Money(cents=41_200)), None),
    "decision.period": (
        PeriodValue(value=DatePeriod(start=date(2026, 9, 1), end=date(2027, 8, 31))),
        None,
    ),
    "decision.income_basis_monthly": (
        MoneyValue(value=Money(cents=98_000)),
        SlotUnit.EUR_PER_MONTH,
    ),
    "decision.decision_date": (DateValue(value=date(2026, 8, 28)), None),
    "decision.sent_date": (DateValue(value=date(2026, 8, 29)), None),
    "decision.appeal.period_days": (IntegerValue(value=30), SlotUnit.DAYS),
    "deadline.due_date": (DateValue(value=date(2026, 10, 5)), None),
}


@pytest.mark.parametrize("name", sorted(SLOT_NAMES))
def test_every_allowed_slot_resolves_from_its_object(name: str) -> None:
    source = decision()
    due = deadline(source)
    ref = due.id if name.startswith("deadline.") else source.id
    sources = SlotSources(decisions={source.id: source}, deadlines={due.id: due}, subject=None)
    resolved = resolve_slot(ValueSlot(slot=name, ref=ref), sources)
    assert resolved is not None
    value, unit = EXPECTED[name]
    assert (resolved.value, resolved.unit, resolved.ref) == (value, unit, ref)
    expected = ProvenanceKind.CALCULATED if name == "deadline.due_date" else ProvenanceKind.DOCUMENT
    assert resolved.provenance is expected


def test_a_corrected_field_is_the_users_value() -> None:
    source = decision(corrected_fields=(DecisionField.AMOUNT,))
    sources = SlotSources(decisions={source.id: source}, deadlines={}, subject=None)
    resolved = resolve_slot(ValueSlot(slot="decision.amount", ref=source.id), sources)
    assert resolved is not None and resolved.provenance is ProvenanceKind.USER
    period = resolve_slot(ValueSlot(slot="decision.period", ref=source.id), sources)
    assert period is not None and period.provenance is ProvenanceKind.DOCUMENT


def test_a_case_claim_with_slots_resolves_them_in_part_order() -> None:
    run = Run()
    source = decision()
    due = deadline(source)
    decision_handle, deadline_handle = run.returned(source), run.returned(due)
    result = checked(
        run.check(
            {
                "kind": "case",
                "parts": [
                    text("TEST tuki on "),
                    slot("decision.amount", decision_handle),
                    text(" ja valitus viimeistään "),
                    slot("deadline.due_date", deadline_handle),
                    text("."),
                ],
                "cites": [decision_handle, deadline_handle],
            }
        )
    )
    assert [s.slot for s in result.slots] == ["decision.amount", "deadline.due_date"]
    assert result.claim.parts[1] == ValueSlot(slot="decision.amount", ref=source.id)
    assert result.claim.parts[3] == ValueSlot(slot="deadline.due_date", ref=due.id)


def test_a_decision_slot_without_ref_reads_the_subject_decision() -> None:
    run = Run()
    source = decision()
    handle = run.returned(source)
    run.subject = source.id
    result = checked(
        run.check(
            {"kind": "case", "parts": [text("TEST "), slot("decision.amount")], "cites": [handle]}
        )
    )
    # Stored with the subject's id, so a later read needs no subject.
    assert result.claim.parts[1] == ValueSlot(slot="decision.amount", ref=source.id)


def test_a_subject_decision_no_tool_returned_refuses_the_claim() -> None:
    # Stored and set as the subject, but neither a tool nor the caller gave it to the run.
    run = Run()
    cited = run.returned(decision())
    subject = decision()
    run.decisions[subject.id] = subject
    run.subject = subject.id
    result = run.check(
        {"kind": "case", "parts": [text("TEST "), slot("decision.amount")], "cites": [cited]}
    )
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


@pytest.mark.parametrize(
    "name", ["decision.amount", "deadline.due_date"], ids=["no subject", "deadline without ref"]
)
def test_a_slot_without_ref_or_subject_does_not_resolve(name: str) -> None:
    run = Run()
    handle = run.returned(decision())
    result = run.check({"kind": "case", "parts": [text("TEST "), slot(name)], "cites": [handle]})
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_a_slot_reading_an_object_no_tool_returned_refuses_the_claim() -> None:
    run = Run()
    cited = run.returned(decision())
    other = run.handles.handle(new_id())
    result = run.check(
        {"kind": "case", "parts": [slot("decision.amount", other)], "cites": [cited]}
    )
    assert result is ClaimRefusal.OBJECT_NOT_RETURNED


def test_a_slot_ref_no_tool_gave_out_is_an_unknown_reference() -> None:
    run = Run()
    cited = run.returned(decision())
    result = run.check(
        {"kind": "case", "parts": [slot("decision.amount", "ref-42")], "cites": [cited]}
    )
    assert result is ClaimRefusal.UNKNOWN_REFERENCE


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("decision.unknown_value", {}),
        ("Decision Amount", {}),
        ("deadline.due_date", {}),  # a deadline slot naming a decision
        ("decision.sent_date", {"sent_date": None}),
        ("decision.appeal.period_days", {"appeal": None}),
        ("decision.amount", {"status": DecisionStatus.DISMISSED}),
    ],
    ids=["unknown name", "not a slot name", "wrong object", "empty", "no appeal", "dismissed"],
)
def test_a_slot_without_a_stored_value_refuses_the_claim(
    name: str, changes: dict[str, Any]
) -> None:
    run = Run()
    handle = run.returned(decision(**changes))
    result = run.check({"kind": "case", "parts": [slot(name, handle)], "cites": [handle]})
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_a_dismissed_deadline_has_no_due_date_to_say() -> None:
    run = Run()
    source = decision()
    handle = run.returned(deadline(source, status=DeadlineStatus.DISMISSED))
    result = run.check(
        {"kind": "case", "parts": [slot("deadline.due_date", handle)], "cites": [handle]}
    )
    assert result is ClaimRefusal.UNRESOLVED_SLOT


def test_the_evidence_keeps_every_distinct_output_of_an_object() -> None:
    # A summary in a list, then the object's own detail: the judge reads both.
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    ref = ObjectRef(type=ObjectType.DECISION, id=new_id())
    evidence.add(ToolOutput(text=redact('{"summary": true}'), objects=(ref,)))
    evidence.add(ToolOutput(text=redact('{"detail": true}'), objects=(ref,)))
    evidence.add(ToolOutput(text=redact('{"summary": true}'), objects=(ref,)))
    assert evidence.objects[ref] == ('{"summary": true}', '{"detail": true}')
    assert evidence.object_ref(ref.id) == ref


def test_the_written_kinds_are_the_domains_but_calculation() -> None:
    # The chat agent's, explainer's and drafter's output schemas keep their three kinds (phase
    # 11's R1); the What if assistant's calculation claims are written another way (task 11.4).
    from raindeer.agents import claims as written

    assert {k.value for k in written.ClaimKind} == {k.value for k in ClaimKind} - {"calculation"}
