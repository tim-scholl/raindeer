"""Tax card after the reference set (task 3.3b): the person's page with rates, income limit and
the basis of the calculation, and a second page for the employer. Not a catalog type: intake
classifies it as not recognized.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak

from raindeer.domain.values import Money
from raindeer.evals.documents.formatting import SPACED_HYPHEN, format_amount, format_date
from raindeer.evals.documents.layout import (
    HEADING,
    LOGO,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    grid,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError


class _Layout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BasisRow(_Layout):
    label: str
    amount: Money


class TaxCardLayout(_Layout):
    issued: date
    # "Perusverokortti" or "Muutosverokortti".
    kind: str
    intro: list[str]
    municipality: str
    base_rate: Decimal
    income_limit: Money
    additional_rate: Decimal
    valid_from: date
    valid_until: date
    basis: list[BasisRow]
    notes: list[str]


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: tax cards are rendered in Finnish only")
    layout = TaxCardLayout.model_validate(source.layout)
    if layout.valid_from > layout.valid_until:
        raise SourceError(f"{source.id}: the validity ends before it starts")
    sender = source.party("sender")
    person = source.party("person")
    year = layout.valid_from.year
    width = 170 * mm

    identity = [("Nimi", person.name)]
    if person.hetu:
        identity.append(("Henkilötunnus", person.hetu))
    widths = (75 * mm, 95 * mm)

    flowables: list[Flowable] = [
        columns(
            [text(sender.name, LOGO), lines(address_lines(sender)[1:], SMALL)],
            [
                text(f"VEROKORTTI {year}", TITLE),
                text(format_date(layout.issued, "fi")),
                text(layout.kind),
            ],
            (110 * mm, 60 * mm),
        ),
        space(8),
        lines(address_lines(person)),
        space(8),
        text("Verokortti palkkaa ja etuuksia varten", HEADING),
        *[text(paragraph) for paragraph in layout.intro],
        key_values([*identity, (f"Kotikunta {year}", layout.municipality)], widths),
        text("Verokorttisi", HEADING),
        key_values(_rates(layout), widths),
        space(2),
        text(
            "Perusprosentin mukaan pidätetään veroa tuloista siihen asti, kunnes tulosi "
            "ylittävät tulorajan. Tulorajan ylittävästä osasta pidätetään veroa lisäprosentin "
            "mukaan. Tuloraja koskee kaikkia tuloja, jotka saat vuoden aikana kaikilta maksajilta."
        ),
        text("Verokortin laskennassa käytetyt tiedot", HEADING),
        grid(
            ["Tieto", "Euroa"],
            [[row.label, format_amount(row.amount)] for row in layout.basis],
            [width * 0.75, width * 0.25],
            [1],
        ),
        space(2),
        *[text(note) for note in layout.notes],
        PageBreak(),
        text(f"VEROKORTTI PALKANMAKSAJALLE {year}", TITLE),
        text(
            "Anna tämä sivu palkanmaksajallesi. Palkanmaksaja ei tarvitse verokortin muita sivuja."
        ),
        key_values([*identity, *_rates(layout)], widths),
        space(4),
        text(
            "Palkanmaksaja: pidätä veroa perusprosentin mukaan, kunnes tulorajaan asti maksetut "
            "tulot ylittyvät, ja sen jälkeen lisäprosentin mukaan."
        ),
    ]
    return Document(flowables=flowables, language="fi", title=source.id)


def _rates(layout: TaxCardLayout) -> list[tuple[str, str]]:
    year = layout.valid_from.year
    limit_period = f"1.1.{year}{SPACED_HYPHEN}31.12.{year}"
    validity = (
        f"{format_date(layout.valid_from, 'fi')}{SPACED_HYPHEN}"
        f"{format_date(layout.valid_until, 'fi')}"
    )
    return [
        ("Ennakonpidätysprosentti (perusprosentti)", _format_rate(layout.base_rate)),
        (f"Tuloraja {limit_period}", f"{format_amount(layout.income_limit)} euroa"),
        ("Lisäprosentti", _format_rate(layout.additional_rate)),
        ("Voimassa", validity),
    ]


def _format_rate(rate: Decimal) -> str:
    return f"{rate:.1f} %".replace(".", ",")
