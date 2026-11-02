"""Verified claims as the views show them (ADR-0024): explanations, chat answers and drafted
draft fields share these models.

Only claims the verifier passed are shown; their slots are resolved and their citations carry
what a popover needs, so the frontend never looks a value or a section up on its own.
"""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, NonNegativeInt

from raindeer.domain.claims import CatalogEntry, ClaimKind, ResolvedSlot, TextRun
from raindeer.domain.corpus import Language, SectionKey, StatuteId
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


CitationView = Annotated[
    LegalCitationView | ObjectCitationView | CatalogCitationView, Field(discriminator="type")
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
