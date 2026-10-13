"""One renderer per document type; out-of-scope types share generic layouts. A source's
template (tax card, contract, offer with a draft; task 3.3b) wins over its type."""

from collections.abc import Callable

from pydantic import ValidationError

from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.layout import Document
from raindeer.evals.documents.renderers import (
    employment_contract,
    incomes_register_extract,
    invoice,
    kela_decision,
    letters,
    offer,
    payslip,
    rental_agreement,
    tax_card,
)
from raindeer.evals.documents.sources import Source, SourceError, Template

Renderer = Callable[[Source], Document]

RENDERERS: dict[DocumentType | None, Renderer] = {
    DocumentType.KELA_DECISION: kela_decision.render,
    DocumentType.INCOMES_REGISTER_EXTRACT: incomes_register_extract.render,
    DocumentType.PAYSLIP: payslip.render,
    DocumentType.RENTAL_AGREEMENT: rental_agreement.render,
    DocumentType.INVOICE: invoice.render,
    DocumentType.EMPLOYMENT_SERVICES_LETTER: letters.render_letter,
    DocumentType.RECEIPT: letters.render_receipt,
    None: letters.render_letter,
}


TEMPLATES: dict[Template, Renderer] = {
    Template.TAX_CARD: tax_card.render,
    Template.EMPLOYMENT_CONTRACT: employment_contract.render,
    Template.OFFER: offer.render,
}


def render(source: Source) -> Document:
    if source.template is not None:
        renderer: Renderer | None = TEMPLATES[source.template]
    else:
        renderer = RENDERERS.get(source.type)
    if renderer is None:
        raise SourceError(f"{source.id}: no renderer for {source.type}")
    try:
        return renderer(source)
    except ValidationError as error:
        raise SourceError(f"{source.id}: {error}") from error
