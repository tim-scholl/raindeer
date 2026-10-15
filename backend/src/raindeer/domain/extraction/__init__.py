"""Extraction output models, one per extracted document type (ADR-0016).

Models return values only, no confidence. Every leaf is required and nullable: the model
answers null for a value the document lacks. Specs: `docs/catalog/documents/<type>.yaml`.
"""

from types import MappingProxyType
from typing import Final

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.incomes_register_extract import IncomesRegisterExtraction
from raindeer.domain.extraction.invoice import InvoiceExtraction
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.extraction.payslip import PayslipExtraction
from raindeer.domain.extraction.rental_agreement import RentalAgreementExtraction
from raindeer.domain.kinds import DocumentType

# Stored with every extraction (`extractions.schema_version`); raise it when a model changes shape.
EXTRACTION_SCHEMA_VERSION: Final = "1"

# Employment services letters and receipts are classified, not extracted (ADR-0016).
EXTRACTION_MODELS: MappingProxyType[DocumentType, type[DomainModel]] = MappingProxyType(
    {
        DocumentType.KELA_DECISION: KelaDecisionExtraction,
        DocumentType.INCOMES_REGISTER_EXTRACT: IncomesRegisterExtraction,
        DocumentType.PAYSLIP: PayslipExtraction,
        DocumentType.RENTAL_AGREEMENT: RentalAgreementExtraction,
        DocumentType.INVOICE: InvoiceExtraction,
    }
)
