"""Rental agreement for a dwelling: parties, the flat, term, rent, charges, deposit, signatures.

The tenant's address is the rented flat, so the flat's street comes from the tenant party
(every PII value comes from `parties`).
"""

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.domain.extraction.rental_agreement import RentalAgreementExtraction
from raindeer.evals.documents.formatting import MISSING, format_date, format_money
from raindeer.evals.documents.layout import (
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
from raindeer.evals.documents.sources import Party, Source, SourceError

_CONTACT_LABELS = {"phone": "Puh.", "email": "Sähköposti", "iban": "Tilinumero"}


class RentalAgreementLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    apartment: str
    utilities_label: str
    # Printed instead of an amount when `utilities_monthly` is null.
    utilities_note: str | None = None
    rent_due: str
    terms: list[str]
    signed_place: str


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: rental agreements are rendered in Finnish only")
    values = RentalAgreementExtraction.model_validate(source.values)
    layout = RentalAgreementLayout.model_validate(source.layout)
    landlord = source.party("landlord")
    tenant = source.party("tenant")
    if not tenant.street or not tenant.postal_city:
        raise SourceError(f"{source.id}: the tenant's address is the flat")
    if values.utilities_monthly is None and layout.utilities_note is None:
        raise SourceError(f"{source.id}: utilities_note is needed without utilities")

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


def _party_lines(party: Party, *, with_address: bool = True) -> list[str]:
    found = [party.name]
    if party.hetu:
        found.append(f"Henkilötunnus {party.hetu}")
    if with_address and party.street:
        found.append(party.street)
    if with_address and party.postal_city:
        found.append(party.postal_city)
    return found + contact_lines(party, _CONTACT_LABELS)
