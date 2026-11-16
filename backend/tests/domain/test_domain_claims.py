"""Claims, value slots and citation references (ADR-0024): agent text is parts, never numbers."""

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    CatalogCitation,
    Claim,
    ClaimKind,
    ClaimPart,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    TextRun,
    ValueSlot,
    VerifiedText,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import Money, MoneyValue

PART = TypeAdapter[ClaimPart](ClaimPart)


def _legal(*parts: TextRun | ValueSlot) -> Claim:
    return Claim(
        kind=ClaimKind.LEGAL,
        parts=parts,
        citations=(SectionCitation(section_version_id=new_id()),),
    )


def test_a_claim_of_text_runs_and_slots() -> None:
    claim = _legal(
        TextRun(text="Asumistukesi on "),
        ValueSlot(slot="decision.amount"),
        TextRun(text=" kuukaudessa."),
    )
    assert [type(part) for part in claim.parts] == [TextRun, ValueSlot, TextRun]


@pytest.mark.parametrize(
    "text",
    [
        "Tuki on 452 euroa.",
        "Valitusaika on 30 päivää.",
        # Arabic-Indic, full-width and superscript digits, and a vulgar fraction.
        "٣٠ päivää",
        "\uff13\uff10 päivää",
        "neliömetri m²",
        "½ kuukautta",
    ],
)
def test_a_text_run_with_a_digit_is_refused(text: str) -> None:
    with pytest.raises(ValidationError, match="digit"):
        TextRun(text=text)


def test_a_text_run_without_digits_is_kept() -> None:
    assert TextRun(text="Valitusaika on kolmekymmentä päivää.").text.startswith("Valitusaika")


def test_an_empty_text_run_is_refused() -> None:
    with pytest.raises(ValidationError):
        TextRun(text="")


@pytest.mark.parametrize("slot", ["amount", "Decision.amount", "decision..amount", "decision.1x"])
def test_a_slot_name_is_a_dotted_identifier(slot: str) -> None:
    with pytest.raises(ValidationError):
        ValueSlot(slot=slot)


def test_a_slot_may_name_its_object() -> None:
    deadline_id = new_id()
    slot = ValueSlot(slot="deadline.due_date", ref=deadline_id)
    assert slot.ref == deadline_id


def test_parts_are_discriminated_by_type() -> None:
    assert isinstance(PART.validate_python({"type": "text", "text": "Tuki "}), TextRun)
    assert isinstance(PART.validate_python({"type": "slot", "slot": "decision.amount"}), ValueSlot)


def test_a_claim_needs_parts_and_citations() -> None:
    with pytest.raises(ValidationError):
        Claim(
            kind=ClaimKind.LEGAL,
            parts=(),
            citations=(SectionCitation(section_version_id=new_id()),),
        )
    with pytest.raises(ValidationError):
        Claim(kind=ClaimKind.LEGAL, parts=(TextRun(text="Tuki."),), citations=())


@pytest.mark.parametrize(
    ("kind", "citation"),
    [
        (ClaimKind.LEGAL, SectionCitation(section_version_id=new_id())),
        (ClaimKind.CASE, ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=new_id()))),
        (ClaimKind.CATALOG, CatalogCitation(entry="referral.legal_aid")),
        # A What if answer's simulation or estimate (ADR-0033, task 11.3).
        (
            ClaimKind.CALCULATION,
            CalculationCitation(result=CalculationResult.ESTIMATE, result_id=new_id()),
        ),
    ],
)
def test_each_kind_cites_its_own_source(
    kind: ClaimKind,
    citation: SectionCitation | ObjectCitation | CatalogCitation | CalculationCitation,
) -> None:
    claim = Claim(kind=kind, parts=(TextRun(text="Lause."),), citations=(citation,))
    assert claim.citations == (citation,)
    for other in ClaimKind:
        if other is not kind:
            with pytest.raises(ValidationError, match="cites"):
                Claim(kind=other, parts=(TextRun(text="Lause."),), citations=(citation,))


@pytest.mark.parametrize("entry", ["legal_aid", "Referral.legal_aid", "referral.", "referral.a b"])
def test_a_catalog_entry_is_a_dotted_code(entry: str) -> None:
    with pytest.raises(ValidationError):
        CatalogCitation(entry=entry)


def test_a_resolved_slot_carries_its_value_and_provenance() -> None:
    slot = ResolvedSlot(
        slot="decision.amount",
        value=MoneyValue(value=Money(cents=45_200)),
        provenance=ProvenanceKind.DOCUMENT,
    )
    assert slot.type == "slot"
    assert slot.ref is None and slot.unit is None


def test_verified_text_counts_what_the_verifier_removed() -> None:
    text = VerifiedText(claims=(_legal(TextRun(text="Lause.")),), removed_claims=2)
    assert text.removed_claims == 2
    with pytest.raises(ValidationError):
        VerifiedText(claims=(), removed_claims=-1)
