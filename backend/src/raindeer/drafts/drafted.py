"""A drafted field's text from its verified claims (task 7.14, ADR-0024, ADR-0025). Pure.

The claims of a field read as one paragraph in the letter's language. A slot is written with the
stored value it resolved to; a legal claim names its sections from the corpus, `(938/2014, 34 §)`,
before its closing mark. The model writes no digit (ADR-0024), so every digit in a drafted field
comes from a stored value or a section's statute number and label. A case claim cites the decision
the letter is about, which goes with it as an attachment, so nothing is added for it.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Final, NamedTuple
from uuid import UUID

from raindeer.domain.claims import ResolvedSlot, SectionCitation, ShownClaim, SlotUnit, TextRun
from raindeer.domain.kinds import Locale
from raindeer.domain.values import DateValue, IntegerValue, MoneyValue, PeriodValue

_CLOSING: Final = ".!?"
# Space the model leaves between a slot and the punctuation after it.
_SPACE_BEFORE_MARK: Final = re.compile(r"\s+([.,;:!?])")
_PER_MONTH: Final = {Locale.FI: "€/kk", Locale.SV: "€/mån"}
_FROM: Final = {Locale.FI: "{start} alkaen", Locale.SV: "fr.o.m. {start}"}


class SectionLabel(NamedTuple):
    """How the letter names a cited section version: its statute's number and its label."""

    statute_id: str
    label: str


def _date(day: date) -> str:
    # Finnish and Swedish letters in Finland both write 28.9.2026, as the body does.
    return f"{day.day}.{day.month}.{day.year}"


def _money(cents: int) -> str:
    whole, part = divmod(abs(cents), 100)
    grouped = f"{whole:,}".replace(",", " ")
    sign = "-" if cents < 0 else ""
    return f"{sign}{grouped},{part:02d}"


def slot_text(slot: ResolvedSlot, language: Locale) -> str:
    """A slot's stored value as the letter writes it. Raises ValueError for a value kind no
    draft or claim slot has."""
    value = slot.value
    match value:
        case MoneyValue():
            unit = _PER_MONTH[language] if slot.unit is SlotUnit.EUR_PER_MONTH else "€"
            return f"{_money(value.value.cents)} {unit}"
        case DateValue():
            return _date(value.value)
        case PeriodValue():
            start = _date(value.value.start)
            if value.value.end is None:
                return _FROM[language].format(start=start)
            return f"{start}–{_date(value.value.end)}"  # noqa: RUF001 - a period's en dash
        case IntegerValue():
            # A count of days goes bare: the model writes the word after it in its case
            # ("päivänä", "päivän kuluessa", "dagar efter"), as the recordings show.
            return str(value.value)
    raise ValueError(f"no letter text for a {value.type.value} slot value")


def _sections(shown: ShownClaim, labels: Mapping[UUID, SectionLabel]) -> list[str]:
    """The claim's cited sections as the letter names them, each once, in citation order."""
    named: list[str] = []
    for citation in shown.claim.citations:
        if not isinstance(citation, SectionCitation):
            continue
        found = labels.get(citation.section_version_id)
        if found is None:
            raise ValueError("a cited section version has no label")
        text = f"{found.statute_id}, {found.label}"
        if text not in named:
            named.append(text)
    return named


def claim_text(shown: ShownClaim, labels: Mapping[UUID, SectionLabel], language: Locale) -> str:
    """One claim as a sentence of the letter. Raises ValueError for a section without a label."""
    slots = iter(shown.slots)
    text = "".join(
        part.text if isinstance(part, TextRun) else slot_text(next(slots), language)
        for part in shown.claim.parts
    )
    text = _SPACE_BEFORE_MARK.sub(r"\1", " ".join(text.split()))
    sections = _sections(shown, labels)
    if not sections:
        return text
    cited = f" ({'; '.join(sections)})"
    if text and text[-1] in _CLOSING:
        return f"{text[:-1].rstrip()}{cited}{text[-1]}"
    return f"{text}{cited}"


def field_text(
    claims: Sequence[ShownClaim], labels: Mapping[UUID, SectionLabel], language: Locale
) -> str:
    """A drafted field's claims as one paragraph."""
    return " ".join(claim_text(claim, labels, language) for claim in claims)


def fitting(
    claims: Sequence[ShownClaim],
    labels: Mapping[UUID, SectionLabel],
    language: Locale,
    *,
    max_length: int,
) -> list[ShownClaim]:
    """The leading claims whose paragraph stays within the field's limit."""
    kept: list[ShownClaim] = []
    for claim in claims:
        if len(field_text([*kept, claim], labels, language)) > max_length:
            break
        kept.append(claim)
    return kept
