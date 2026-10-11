"""One renderer per document type; out-of-scope types share generic layouts."""

from collections.abc import Callable

from pydantic import ValidationError

from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.layout import Document
from raindeer.evals.documents.renderers import (
    incomes_register_extract,
    invoice,
    kela_decision,
    letters,
    payslip,
    rental_agreement,
)
from raindeer.evals.documents.sources import Source, SourceError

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


def render(source: Source) -> Document:
    renderer = RENDERERS.get(source.type)
    if renderer is None:
        raise SourceError(f"{source.id}: no renderer for {source.type}")
    try:
        return renderer(source)
    except ValidationError as error:
        raise SourceError(f"{source.id}: {error}") from error
