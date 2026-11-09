"""A drafted field's text from its verified claims (task 7.14, ADR-0024, ADR-0025).

The model writes text runs without digits; the letter's digits come only from the slots' stored
values and from the cited sections' statute numbers and labels, which the corpus gives.
"""

from datetime import date
from uuid import UUID, uuid4

import pytest

from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import (
    CodeValue,
    DatePeriod,
    DateValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.drafts.drafted import SectionLabel, claim_text, field_text, fitting, slot_text

DECISION = ObjectRef(type=ObjectType.DECISION, id=uuid4())
S34, S35 = uuid4(), uuid4()
LABELS = {S34: SectionLabel("938/2014", "34 §"), S35: SectionLabel("938/2014", "35 §")}
FI, SV = Locale.FI, Locale.SV


def _slot(
    value: object, unit: SlotUnit | None = None, name: str = "decision.amount"
) -> ResolvedSlot:
    return ResolvedSlot.model_validate(
        {"slot": name, "value": value, "unit": unit, "provenance": ProvenanceKind.DOCUMENT}
    )


def _legal(text: str, *sections: UUID) -> ShownClaim:
    citations = tuple(SectionCitation(section_version_id=s) for s in sections)
    return ShownClaim(
        claim=Claim(kind=ClaimKind.LEGAL, parts=(TextRun(text=text),), citations=citations)
    )


def _case(*parts: str | ResolvedSlot) -> ShownClaim:
    written = tuple(
        TextRun(text=p) if isinstance(p, str) else ValueSlot(slot=p.slot, ref=p.ref) for p in parts
    )
    slots = tuple(p for p in parts if isinstance(p, ResolvedSlot))
    claim = Claim(kind=ClaimKind.CASE, parts=written, citations=(ObjectCitation(object=DECISION),))
    return ShownClaim(claim=claim, slots=slots)


@pytest.mark.parametrize(
    ("slot", "language", "expected"),
    [
        (_slot(MoneyValue(value=Money(cents=41200))), FI, "412,00 €"),
        (_slot(MoneyValue(value=Money(cents=123456789))), FI, "1 234 567,89 €"),
        (_slot(MoneyValue(value=Money(cents=-505))), SV, "-5,05 €"),
        (_slot(MoneyValue(value=Money(cents=91000)), SlotUnit.EUR_PER_MONTH), FI, "910,00 €/kk"),
        (_slot(MoneyValue(value=Money(cents=91000)), SlotUnit.EUR_PER_MONTH), SV, "910,00 €/mån"),
        (_slot(DateValue(value=date(2026, 9, 28))), SV, "28.9.2026"),
        # Bare: the model writes the word for days after the slot, in its grammatical case.
        (_slot(IntegerValue(value=30), SlotUnit.DAYS), FI, "30"),
        (_slot(IntegerValue(value=30), SlotUnit.DAYS), SV, "30"),
        (_slot(IntegerValue(value=7)), FI, "7"),
        (
            _slot(PeriodValue(value=DatePeriod(start=date(2026, 9, 1), end=date(2027, 4, 30)))),
            FI,
            "1.9.2026–30.4.2027",  # noqa: RUF001 - a period's en dash
        ),
        (
            _slot(PeriodValue(value=DatePeriod(start=date(2026, 9, 1), end=None))),
            FI,
            "1.9.2026 alkaen",
        ),
        (
            _slot(PeriodValue(value=DatePeriod(start=date(2026, 9, 1), end=None))),
            SV,
            "fr.o.m. 1.9.2026",
        ),
    ],
)
def test_slot_values_in_the_letters_language(
    slot: ResolvedSlot, language: Locale, expected: str
) -> None:
    assert slot_text(slot, language) == expected


def test_a_value_kind_no_draft_slot_has_is_refused() -> None:
    with pytest.raises(ValueError, match="slot value"):
        slot_text(_slot(CodeValue(value="test")), FI)


def test_a_case_claim_reads_with_its_values() -> None:
    claim = _case(
        "Päätöksessä tuloiksi on merkitty ",
        _slot(MoneyValue(value=Money(cents=91000)), SlotUnit.EUR_PER_MONTH),
        ".",
    )
    # A case claim cites the decision attached to the letter: nothing is added.
    assert claim_text(claim, LABELS, FI) == "Päätöksessä tuloiksi on merkitty 910,00 €/kk."


def test_a_legal_claim_names_its_sections_before_its_full_stop() -> None:
    claim = _legal("Päätökseen saa hakea muutosta valittamalla.", S34)
    assert (
        claim_text(claim, LABELS, FI)
        == "Päätökseen saa hakea muutosta valittamalla (938/2014, 34 §)."
    )


def test_each_section_once_in_citation_order() -> None:
    claim = _legal("Valitus toimitetaan Kelaan  ", S35, S34, S35)
    expected = "Valitus toimitetaan Kelaan (938/2014, 35 §; 938/2014, 34 §)"
    assert claim_text(claim, LABELS, FI) == expected


@pytest.mark.parametrize("end", ["?", "!"])
def test_other_closing_marks_stay_last(end: str) -> None:
    claim = _legal(f"Onko näin{end}", S34)
    assert claim_text(claim, LABELS, FI) == f"Onko näin (938/2014, 34 §){end}"


def test_a_section_without_its_label_is_refused() -> None:
    with pytest.raises(ValueError, match="label"):
        claim_text(_legal("Laki.", uuid4()), LABELS, FI)


def test_claims_join_into_one_paragraph() -> None:
    claims = [_legal("Ensin.", S34), _case("Sitten.")]
    assert field_text(claims, LABELS, FI) == "Ensin (938/2014, 34 §). Sitten."
    assert field_text([], LABELS, FI) == ""


def test_the_model_written_text_has_no_digit_only_values_and_labels_do() -> None:
    claims = [
        _legal("Valitusaika on kolmekymmentä päivää.", S35),
        _case(
            "Päätös on annettu ",
            _slot(DateValue(value=date(2026, 9, 28)), name="decision.decision_date"),
            ".",
        ),
    ]
    text = field_text(claims, LABELS, FI)
    written = "".join(
        part.text for c in claims for part in c.claim.parts if isinstance(part, TextRun)
    )
    assert not any(char.isnumeric() for char in written)
    assert text == (
        "Valitusaika on kolmekymmentä päivää (938/2014, 35 §). Päätös on annettu 28.9.2026."
    )


def test_fitting_keeps_the_leading_claims_within_the_limit() -> None:
    claims = [_case("Yksi."), _case("Kaksi."), _case("Kolme.")]
    assert fitting(claims, LABELS, FI, max_length=100) == claims
    # "Yksi. Kaksi." is twelve characters; the third claim would pass the limit.
    assert fitting(claims, LABELS, FI, max_length=12) == claims[:2]
    assert fitting(claims, LABELS, FI, max_length=11) == claims[:1]
    assert fitting(claims, LABELS, FI, max_length=3) == []


def test_spaces_the_model_leaves_around_marks_are_tidied() -> None:
    claim = _case(
        "Tukea on myönnetty  ",
        _slot(MoneyValue(value=Money(cents=3721))),
        " .",
    )
    assert claim_text(claim, LABELS, FI) == "Tukea on myönnetty 37,21 €."
