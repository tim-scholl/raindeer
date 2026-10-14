"""One YAML source per synthetic document: golden values, the people in it, layout data.

`values` is the golden truth in the shape of the type's extraction model (task 3.2); the
renderer prints it, so the document and the golden file can't disagree. Every person and
identifier placed on the page comes from `parties`, which is how the generator knows each PII
value it placed (ADR-0017: redaction recall is measured, not assumed).
"""

import hashlib
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.formatting import Language


class SourceError(ValueError):
    """A source file can't be read or doesn't fit its type."""


class HardCase(StrEnum):
    """Difficulties built in on purpose (task 3.3, the restyle's in task 3.3a)."""

    TWO_PERIODS = "two_periods"
    MISSING_SENT_DATE = "missing_sent_date"
    NET_MISPRINT = "net_misprint"
    AMOUNT_LINE_BREAK = "amount_line_break"
    # A payslip's year-to-date gross next to, and different from, the month's.
    YTD_TOTALS = "ytd_totals"
    # A lease's first rent review date next to its start date.
    REVIEW_DATE = "review_date"
    # A decision period whose end date wraps to the next line.
    PERIOD_LINE_BREAK = "period_line_break"
    # Two wage payments from one payer in one month: the register's month total is neither.
    REGISTER_MONTH_TOTAL = "register_month_total"


class Template(StrEnum):
    """Renderers for documents the catalog's renderers don't cover (task 3.3b)."""

    TAX_CARD = "tax_card"
    EMPLOYMENT_CONTRACT = "employment_contract"
    # An offer letter with an unsigned draft lease or contract attached.
    OFFER = "offer"


class PiiCategory(StrEnum):
    """The categories ADR-0017 redacts; postal code and municipality are kept, so not listed."""

    NAME = "name"
    ADDRESS = "address"
    HETU = "hetu"
    IBAN = "iban"
    PHONE = "phone"
    EMAIL = "email"


class _Source(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Party(_Source):
    """A person or organisation on the page. An organisation's name and street aren't PII."""

    name: str = Field(min_length=1)
    organisation: bool = False
    street: str | None = None
    postal_city: str | None = None
    hetu: str | None = None
    iban: str | None = None
    phone: str | None = None
    email: str | None = None

    def pii(self) -> dict[PiiCategory, str]:
        values = {
            PiiCategory.HETU: self.hetu,
            PiiCategory.IBAN: self.iban,
            PiiCategory.PHONE: self.phone,
            PiiCategory.EMAIL: self.email,
        }
        if not self.organisation:
            values[PiiCategory.NAME] = self.name
            values[PiiCategory.ADDRESS] = self.street
        return {category: value for category, value in values.items() if value is not None}


class Source(_Source):
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    # None: a document that is none of the catalog's types (classified as not recognized).
    type: DocumentType | None
    # Documents of one persona belong to one test user (the cross-check needs them together).
    persona: str = Field(pattern=r"^[a-z]+$")
    language: Language
    # The day the user received it; validation rules count from it (task 3.6).
    received: date
    hard_cases: tuple[HardCase, ...] = ()
    parties: dict[str, Party] = Field(min_length=1)
    # Per-type layout data, checked by the type's renderer.
    layout: dict[str, Any]
    values: dict[str, Any] | None = None
    # An unsigned draft or an offer: not in force, so never extracted (ADR-0016, 2026-10-13).
    # A draft lease keeps its values to print them; they aren't golden.
    draft: bool = False
    template: Template | None = None
    # Also rendered in a second design with the same values (task 3.3d), so the eval can tell
    # whether extraction survives a redesign.
    restyled: bool = False
    # Of the file's bytes; set by `read`, so renderings can be traced to the source they came from.
    sha256: str

    @model_validator(mode="after")
    def _values_fit_the_type(self) -> Self:
        if self.type is DocumentType.UNCLASSIFIED:
            raise ValueError("use type: null for a document that matches no type")
        model = EXTRACTION_MODELS.get(self.type) if self.type is not None else None
        if (model is None) != (self.values is None):
            raise ValueError("values are required exactly for the extracted types")
        if model is not None:
            model.model_validate(self.values)
        if (self.template is Template.OFFER) != self.draft:
            raise ValueError("an offer carries a draft, and only an offer is a draft")
        if self.template is Template.OFFER:
            if self.type not in (DocumentType.RENTAL_AGREEMENT, None):
                raise ValueError("a draft is a lease (rental_agreement) or a contract (null)")
        elif self.template is not None and self.type is not None:
            raise ValueError("a template renders a document of no catalog type")
        if self.restyled and self.type is not DocumentType.INCOMES_REGISTER_EXTRACT:
            raise ValueError("only an Incomes Register extract has a second design")
        return self

    @classmethod
    def read(cls, path: Path) -> Self:
        try:
            content = path.read_bytes()
            raw = yaml.safe_load(content)
            if not isinstance(raw, dict):
                raise SourceError(f"{path.name}: not a mapping")
            raw["sha256"] = hashlib.sha256(content).hexdigest()
            return cls.model_validate(raw)
        except (OSError, yaml.YAMLError, ValidationError) as error:
            raise SourceError(f"{path.name}: {error}") from error

    def extraction(self) -> DomainModel | None:
        """The golden values as the type's extraction model; None for out-of-scope documents
        and drafts."""
        if self.type is None or self.values is None or self.draft:
            return None
        model = EXTRACTION_MODELS.get(self.type)
        return model.model_validate(self.values) if model is not None else None

    def extraction_dict(self) -> dict[str, Any]:
        """The golden values in JSON form; only for the extracted types."""
        extraction = self.extraction()
        if extraction is None:
            raise SourceError(f"{self.id}: {self.type} has no extraction")
        return extraction.model_dump(mode="json")

    def party(self, role: str) -> Party:
        try:
            return self.parties[role]
        except KeyError:
            raise SourceError(f"{self.id}: the layout needs a party {role!r}") from None

    def pii(self) -> dict[PiiCategory, tuple[str, ...]]:
        """Every PII value placed, per category, without repeats, in the order of `parties`."""
        found: dict[PiiCategory, list[str]] = {category: [] for category in PiiCategory}
        for party in self.parties.values():
            for category, value in party.pii().items():
                if value not in found[category]:
                    found[category].append(value)
        return {category: tuple(values) for category, values in found.items()}


def load_sources(directory: Path) -> list[Source]:
    """Every source in the directory, sorted by id. Raises SourceError on any problem."""
    sources = [Source.read(path) for path in sorted(directory.glob("*.yaml"))]
    if not sources:
        raise SourceError(f"{directory}: no sources")
    return sources
