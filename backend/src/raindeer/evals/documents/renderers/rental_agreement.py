"""Rental agreement for a dwelling: parties, the flat, term, rent, charges, deposit, signatures.

Two styles, as both exist (owner, task 3.3a): a form with label and value rows, and numbered
clauses after the co-developer's reference lease. The tenant's address is the rented flat, so
the flat's street comes from the tenant party (every PII value comes from `parties`). A draft
lease attached to a rental offer (task 3.3b) is clause style, marked and unsigned.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.domain.extraction.rental_agreement import RentalAgreementExtraction
from raindeer.evals.documents.formatting import (
    MISSING,
    SPACED_HYPHEN,
    format_date,
    format_money,
)
from raindeer.evals.documents.layout import (
    DRAFT_NOTE,
    DRAFT_TITLE,
    HEADING,
    SMALL,
    TITLE,
    Document,
    columns,
    contact_lines,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import HardCase, Party, Source, SourceError

_CONTACT_LABELS = {"phone": "Puh.", "email": "Sähköposti", "iban": "Tilinumero"}


class RentReview(BaseModel):
    """An index clause; its first review date sits next to the start date (`review_date`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clause: str
    first: date


class RentalAgreementLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    style: Literal["form", "clause"] = "form"
    # Clause style only.
    contract_number: str | None = None
    landlord_business_id: str | None = None
    rent_review: RentReview | None = None
    apartment: str
    utilities_label: str
    # Printed instead of an amount when `utilities_monthly` is null.
    utilities_note: str | None = None
    rent_due: str
    terms: list[str]
    signed_place: str


def render(source: Source) -> Document:
    values, layout = _checked(source, source.layout)
    landlord = source.party("landlord")
    tenant = source.party("tenant")
    if layout.style == "clause":
        clauses = _clause_flowables(source, values, layout, draft=False)
        return Document(flowables=clauses, language="fi", title=source.id)
    if (
        layout.contract_number is not None
        or layout.rent_review is not None
        or layout.landlord_business_id is not None
    ):
        raise SourceError(
            f"{source.id}: contract number, business id and rent review are clause style only"
        )

    term = []
    if values.start_date is not None:
        term.append(("Vuokrasuhde alkaa", format_date(values.start_date, "fi")))
    if values.end_date is not None:
        term.append(("Sopimuksen laji", "Määräaikainen vuokrasopimus"))
        term.append(("Vuokrasuhde päättyy", format_date(values.end_date, "fi")))
    else:
        term.append(("Sopimuksen laji", "Toistaiseksi voimassa oleva vuokrasopimus"))

    money = []
    if values.rent_monthly is not None:
        money.append(("Vuokra", f"{format_money(values.rent_monthly, 'fi')} / kk"))
    if values.utilities_monthly is not None:
        money.append(
            (layout.utilities_label, f"{format_money(values.utilities_monthly, 'fi')} / kk")
        )
    elif layout.utilities_note is not None:
        money.append((layout.utilities_label, layout.utilities_note))
    money.append(("Maksupäivä", layout.rent_due))
    if values.deposit is not None:
        money.append(("Vuokravakuus", format_money(values.deposit, "fi")))
    else:
        money.append(("Vuokravakuus", "Ei vakuutta"))

    widths = (45 * mm, 125 * mm)
    signed = format_date(values.signed_date, "fi") if values.signed_date else "____________"
    flowables: list[Flowable] = [
        text("ASUINHUONEISTON VUOKRASOPIMUS", TITLE),
        text("1. Vuokranantaja", HEADING),
        lines(_party_lines(landlord)),
        text("2. Vuokralainen", HEADING),
        lines(_party_lines(tenant, with_address=False)),
        text("3. Vuokrattava huoneisto", HEADING),
        key_values(
            [
                ("Osoite", f"{tenant.street}, {tenant.postal_city}"),
                ("Kunta", values.municipality or MISSING),
                ("Huoneisto", layout.apartment),
            ],
            widths,
        ),
        text("4. Vuokrasopimuksen voimassaolo", HEADING),
        key_values(term, widths),
        text("5. Vuokra, maksut ja vakuus", HEADING),
        key_values(money, widths),
        text("6. Muut ehdot", HEADING),
        *[text(term_text) for term_text in layout.terms],
        space(8),
        text(f"{layout.signed_place} {signed}"),
        space(10),
        columns(
            [lines(["________________________", landlord.name]), text("Vuokranantaja", SMALL)],
            [lines(["________________________", tenant.name]), text("Vuokralainen", SMALL)],
            (85 * mm, 85 * mm),
        ),
    ]
    return Document(flowables=flowables, language="fi", title=source.id)


def draft_flowables(source: Source, layout_data: dict[str, Any]) -> list[Flowable]:
    """The draft lease a rental offer carries: clause style, marked, without a signing date."""
    values, layout = _checked(source, layout_data)
    if layout.style != "clause" or values.signed_date is not None:
        raise SourceError(f"{source.id}: a draft lease is clause style and unsigned")
    return _clause_flowables(source, values, layout, draft=True)


def _checked(
    source: Source, layout_data: dict[str, Any]
) -> tuple[RentalAgreementExtraction, RentalAgreementLayout]:
    if source.language != "fi":
        raise SourceError(f"{source.id}: rental agreements are rendered in Finnish only")
    values = RentalAgreementExtraction.model_validate(source.values)
    layout = RentalAgreementLayout.model_validate(layout_data)
    tenant = source.party("tenant")
    if not tenant.street or not tenant.postal_city:
        raise SourceError(f"{source.id}: the tenant's address is the flat")
    if values.utilities_monthly is None and layout.utilities_note is None:
        raise SourceError(f"{source.id}: utilities_note is needed without utilities")
    if (layout.rent_review is not None) != (HardCase.REVIEW_DATE in source.hard_cases):
        raise SourceError(f"{source.id}: a rent review comes exactly with review_date")
    return values, layout


def _clause_flowables(
    source: Source,
    values: RentalAgreementExtraction,
    layout: RentalAgreementLayout,
    *,
    draft: bool,
) -> list[Flowable]:
    """Numbered clauses in running text, as in the reference lease."""
    landlord = source.party("landlord")
    tenant = source.party("tenant")
    if values.municipality is None or values.municipality not in (tenant.postal_city or ""):
        raise SourceError(f"{source.id}: clause style prints the municipality in the address")
    review = layout.rent_review
    if review is not None and values.start_date is not None and review.first <= values.start_date:
        raise SourceError(f"{source.id}: the first rent review comes after the start")

    start = format_date(values.start_date, "fi") if values.start_date else MISSING
    if values.end_date is None:
        term = f"Sopimus on voimassa toistaiseksi {start} alkaen."
    else:
        end = format_date(values.end_date, "fi")
        term = f"Sopimus on määräaikainen ja voimassa ajalla {start}{SPACED_HYPHEN}{end}."

    rent = format_money(values.rent_monthly, "fi") if values.rent_monthly else MISSING
    payment = [f"Vuokra on {rent} kuukaudessa."]
    if values.utilities_monthly is not None:
        utilities = format_money(values.utilities_monthly, "fi")
        payment.append(f"{layout.utilities_label}: {utilities} kuukaudessa.")
    elif layout.utilities_note is not None:
        payment.append(f"{layout.utilities_label}: {layout.utilities_note.lower()}.")
    account = f" {landlord.iban}" if landlord.iban else ""
    payment.append(f"Vuokra maksetaan {layout.rent_due[0].lower()}{layout.rent_due[1:]}{account}.")

    if values.deposit is not None:
        deposit = (
            f"Vuokralainen maksaa vakuutena {format_money(values.deposit, 'fi')} ennen avainten "
            "luovutusta. Vakuus palautetaan, kun vuokrasuhde on päättynyt ja vuokralaisen "
            "velvoitteet on täytetty."
        )
    else:
        deposit = "Vakuutta ei peritä."

    clauses: list[tuple[str, list[str]]] = [
        (
            "Sopijapuolet",
            [
                f"Vuokranantaja: {_party_sentence(landlord, layout.landlord_business_id)}",
                f"Vuokralainen: {_party_sentence(tenant, None, with_address=False)}",
            ],
        ),
        (
            "Vuokrakohde",
            [f"Osoite: {tenant.street}, {tenant.postal_city}. {layout.apartment}."],
        ),
        ("Sopimuksen voimassaolo", [term]),
        ("Vuokra ja sen maksaminen", [" ".join(payment)]),
    ]
    if review is not None:
        first = format_date(review.first, "fi")
        clauses.append(
            ("Vuokran tarkistaminen", [f"{review.clause} Ensimmäinen tarkistus tehdään {first}."])
        )
    clauses += [("Vakuus", [deposit]), ("Muut ehdot", layout.terms)]

    signed = format_date(values.signed_date, "fi") if values.signed_date else "____________"
    title = "VUOKRASOPIMUS ASUINHUONEISTOSTA" + (DRAFT_TITLE if draft else "")
    flowables: list[Flowable] = [text(title, TITLE)]
    if layout.contract_number is not None:
        flowables.append(text(f"Sopimusnumero {layout.contract_number}"))
    if draft:
        flowables.append(
            text(f"{DRAFT_NOTE} Sopimus syntyy, kun molemmat osapuolet ovat allekirjoittaneet sen.")
        )
    for number, (heading, paragraphs) in enumerate(clauses, start=1):
        flowables.append(text(f"{number}. {heading}", HEADING))
        flowables += [text(paragraph) for paragraph in paragraphs]
    flowables += [
        text(f"{len(clauses) + 1}. Allekirjoitukset", HEADING),
        text(
            "Tätä sopimusta on tehty kaksi samasanaista kappaletta, yksi kummallekin "
            "sopijapuolelle."
        ),
        text(f"{layout.signed_place} {signed}"),
        space(10),
        columns(
            [lines(["________________________", landlord.name]), text("Vuokranantaja", SMALL)],
            [lines(["________________________", tenant.name]), text("Vuokralainen", SMALL)],
            (85 * mm, 85 * mm),
        ),
    ]
    return flowables


def _party_sentence(party: Party, business_id: str | None, *, with_address: bool = True) -> str:
    """One party in running text; the IBAN goes into the payment clause instead."""
    parts = [party.name]
    if business_id:
        parts.append(f"Y-tunnus {business_id}")
    if party.hetu:
        parts.append(f"henkilötunnus {party.hetu}")
    if with_address and party.street and party.postal_city:
        parts.append(f"{party.street}, {party.postal_city}")
    if party.phone:
        parts.append(f"puh. {party.phone}")
    if party.email:
        parts.append(f"sähköposti {party.email}")
    return ", ".join(parts) + "."


def _party_lines(party: Party, *, with_address: bool = True) -> list[str]:
    found = [party.name]
    if party.hetu:
        found.append(f"Henkilötunnus {party.hetu}")
    if with_address and party.street:
        found.append(party.street)
    if with_address and party.postal_city:
        found.append(party.postal_city)
    return found + contact_lines(party, _CONTACT_LABELS)
