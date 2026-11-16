"""Verified claims as the views show them (ADR-0024): explanations, chat answers and drafted
draft fields share these models.

Only claims the verifier passed are shown; their slots are resolved and their citations carry
what a popover needs, so the frontend never looks a value or a section up on its own.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, NonNegativeInt
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    CatalogCitation,
    CatalogEntry,
    CitationRef,
    ClaimKind,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    TextRun,
)
from raindeer.domain.corpus import Language, LocatedSection, SectionKey, StatuteId
from raindeer.domain.refs import ObjectRef
from raindeer.queries._view import ViewModel


class LegalCitationView(ViewModel):
    """A section version, as served on `as_of`; its label and statute number come from the
    corpus, never from the model."""

    type: Literal["section_version"]
    # The stored citation, verified (ADR-0024).
    citation_id: UUID
    section_version_id: UUID
    statute_id: StatuteId
    section_key: SectionKey
    label: str
    heading: str | None
    language: Language
    as_of: date


class ObjectCitationView(ViewModel):
    type: Literal["object"]
    object: ObjectRef


class CatalogCitationView(ViewModel):
    type: Literal["catalog"]
    entry: CatalogEntry


class CalculationCitationView(ViewModel):
    """A simulation or an estimate of the same What if answer, by its id (ADR-0033)."""

    type: Literal["calculation"]
    result: CalculationResult
    result_id: UUID


CitationView = Annotated[
    LegalCitationView | ObjectCitationView | CatalogCitationView | CalculationCitationView,
    Field(discriminator="type"),
]
ShownPart = Annotated[TextRun | ResolvedSlot, Field(discriminator="type")]


class ClaimView(ViewModel):
    kind: ClaimKind
    parts: list[ShownPart]
    citations: list[CitationView]


class ClaimsView(ViewModel):
    claims: list[ClaimView]
    # How many claims the verifier removed; the UI says some statements were left out.
    removed_claims: NonNegativeInt


# --- from stored claims ------------------------------------------------------------------------


class ClaimViews:
    """Turns stored claims into views: their slots' values as judged, and each cited section
    version with its statute, label and language, read once for all of them."""

    def __init__(self, located: Mapping[UUID, LocatedSection], as_of: date) -> None:
        self._located = located
        self._as_of = as_of

    @classmethod
    async def load(
        cls, session: AsyncSession, claims: Iterable[ShownClaim], as_of: date
    ) -> "ClaimViews":
        ids = {
            citation.section_version_id
            for shown in claims
            for citation in shown.claim.citations
            if isinstance(citation, SectionCitation)
        }
        return cls(await CorpusRepository(session).located(ids), as_of)

    def claim(self, shown: ShownClaim) -> ClaimView:
        slots = iter(shown.slots)
        parts: list[ShownPart] = [
            part if isinstance(part, TextRun) else next(slots) for part in shown.claim.parts
        ]
        citations = [self._citation(citation) for citation in shown.claim.citations]
        return ClaimView(kind=shown.claim.kind, parts=parts, citations=citations)

    def claims(self, shown: Iterable[ShownClaim], removed_claims: int) -> ClaimsView:
        return ClaimsView(
            claims=[self.claim(claim) for claim in shown], removed_claims=removed_claims
        )

    def _citation(self, citation: CitationRef) -> CitationView:
        match citation:
            case SectionCitation():
                if citation.citation_id is None:
                    raise ValueError("a shown claim's section citation is stored")
                located = self._located[citation.section_version_id]
                version = located.section_version
                return LegalCitationView(
                    type="section_version",
                    citation_id=citation.citation_id,
                    section_version_id=version.id,
                    statute_id=located.statute_id,
                    section_key=located.section_key,
                    label=located.label,
                    heading=version.heading,
                    language=version.language,
                    as_of=self._as_of,
                )
            case ObjectCitation():
                return ObjectCitationView(type="object", object=citation.object)
            case CatalogCitation():
                return CatalogCitationView(type="catalog", entry=citation.entry)
            case CalculationCitation():
                return CalculationCitationView(
                    type="calculation", result=citation.result, result_id=citation.result_id
                )
