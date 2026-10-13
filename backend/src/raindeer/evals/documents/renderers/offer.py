"""An offer letter with the unsigned draft on the next page (task 3.3b): a rental offer with
a draft lease, or a job offer with a draft contract. Not in force, so intake classifies it and
stops with `unsupported_type` whatever the draft's type (ADR-0016, 2026-10-13).
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak

from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.formatting import format_date
from raindeer.evals.documents.layout import (
    BOLD,
    LOGO,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.renderers import employment_contract, rental_agreement
from raindeer.evals.documents.sources import Source, SourceError

# Who sends the offer and who receives it, per draft type.
_ROLES = {
    DocumentType.RENTAL_AGREEMENT: ("landlord", "tenant"),
    None: ("employer", "employee"),
}


class OfferLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    date: date
    business_id: str | None = None
    # A letter prints the recipient's address; an email-like offer doesn't.
    address_block: bool = True
    subject: str | None = None
    body: list[str]
    terms: list[tuple[str, str]] = []
    after: list[str] = []
    closing: list[str]
    # The attached draft's layout, in its renderer's shape.
    draft: dict[str, Any]


def render(source: Source) -> Document:
    if source.language != "fi" or not source.draft:
        raise SourceError(f"{source.id}: an offer is a Finnish draft")
    if source.type not in _ROLES:
        raise SourceError(f"{source.id}: no draft renderer for {source.type}")
    layout = OfferLayout.model_validate(source.layout)
    sender_role, recipient_role = _ROLES[source.type]
    sender = source.party(sender_role)
    recipient = source.party(recipient_role)

    sender_lines = address_lines(sender)[1:]
    if layout.business_id is not None:
        sender_lines.insert(0, f"Y-tunnus {layout.business_id}")
    flowables: list[Flowable] = [
        columns(
            [text(sender.name, LOGO), lines(sender_lines, SMALL)],
            [text(layout.title, TITLE), text(format_date(layout.date, "fi"))],
            (110 * mm, 60 * mm),
        ),
        space(8),
    ]
    if layout.address_block:
        flowables += [lines(address_lines(recipient)), space(8)]
    if layout.subject is not None:
        flowables.append(text(layout.subject, BOLD))
    flowables += [text(paragraph) for paragraph in layout.body]
    if layout.terms:
        flowables += [space(2), key_values(layout.terms, (40 * mm, 130 * mm)), space(2)]
    flowables += [text(paragraph) for paragraph in layout.after]
    closing = list(layout.closing)
    if "contact" in source.parties:
        closing.insert(1, source.party("contact").name)
    flowables += [space(4), lines(closing), PageBreak()]

    if source.type is DocumentType.RENTAL_AGREEMENT:
        flowables += rental_agreement.draft_flowables(source, layout.draft)
    else:
        flowables += employment_contract.draft_flowables(source, layout.draft)
    return Document(flowables=flowables, language="fi", title=source.id)
