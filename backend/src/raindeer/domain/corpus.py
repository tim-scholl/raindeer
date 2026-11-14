"""The legal corpus: statutes, their fetched versions, sections and section versions, references,
chunks, parameters and the corpus audit log (ADR-0020, ADR-0021).

Section versions are the unit of law: one wording of one section in one language, stored once,
with its own validity. Validity is half-open, `[valid_from, valid_to)`: `valid_to` is the next
wording's `valid_from`, or None while in force. Corpus rows are public data, owned by no user.
"""

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    model_validator,
)

from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel, Timestamped


class Language(StrEnum):
    """Finlex's language codes; the app's locales are `domain.kinds.Locale`."""

    FIN = "fin"
    SWE = "swe"


class StatuteType(StrEnum):
    ACT = "act"


class BenefitTag(StrEnum):
    """Which benefit a statute is about; search filters by it (ADR-0021)."""

    HOUSING_ALLOWANCE = "housing_allowance"
    YLEISTUKI = "yleistuki"
    TOIMEENTULOTUKI = "toimeentulotuki"
    PROCEDURE = "procedure"


class RefKind(StrEnum):
    SAME_ACT = "same_act"
    OTHER_ACT = "other_act"


EMBEDDING_DIMENSIONS = 1024
# `original_version` of a section unchanged since enactment.
ORIGINAL_VERSION = "original"

# `938/2014`: number, then year.
StatuteId = Annotated[str, StringConstraints(pattern=r"^[1-9]\d*/\d{4}$")]
# `38`, `8a`; `3:12` in an act that restarts numbering per chapter.
SectionKey = Annotated[str, StringConstraints(pattern=r"^(\d+[a-z]{0,2}:)?\d+[a-z]{0,2}$")]
# A consolidated version is named by its amending act, year and zero-padded number (`20240836`).
VersionNumber = Annotated[str, StringConstraints(pattern=r"^\d{8}$")]
OriginalVersion = Annotated[str, StringConstraints(pattern=r"^(original|\d{8})$")]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonEmptyText = Annotated[str, StringConstraints(min_length=1)]

# After whitespace is collapsed: at most one space between the parts, never inside a number.
_STATUTE_ID = re.compile(r"^0*([1-9]\d*) ?/ ?(\d{4})$")
# A number with up to two letters (`8 a`, `53 aa`), then the word that labels it.
_SECTION = re.compile(r"^(\d+) ?([a-z]{0,2}) ?§?$")
_CHAPTER = re.compile(r"^(\d+) ?([a-z]{0,2}) ?(?:luku|kap\.?)?$")


def _collapse(text: str) -> str:
    """Every whitespace run as one plain space; Finlex mixes thin and plain spaces before `§`."""
    return " ".join(text.split())


def parse_statute_id(text: str) -> StatuteId:
    """`938/2014` from `938/2014`, ` 938 / 2014 ` or `0938/2014`."""
    match = _STATUTE_ID.match(_collapse(text))
    if match is None:
        raise ValueError(f"not a statute id (number/year): {text!r}")
    return f"{match[1]}/{match[2]}"


def statute_year_number(statute_id: StatuteId) -> tuple[int, int]:
    """(year, number) of a statute id, the order of Finlex's URLs."""
    number, year = parse_statute_id(statute_id).split("/")
    return int(year), int(number)


def version_number_of(statute_id: StatuteId) -> VersionNumber:
    """The consolidated version number after an amending act: `836/2024` → `20240836`."""
    year, number = statute_year_number(statute_id)
    if number > 9999:
        raise ValueError(f"statute number too large for a version number: {statute_id!r}")
    return f"{year}{number:04d}"


def statute_of_version(version: str) -> StatuteId:
    """The amending act a version number names: `20240836` → `836/2024`."""
    if re.fullmatch(r"\d{8}", version) is None or int(version[4:]) == 0:
        raise ValueError(f"not a version number (yyyynnnn): {version!r}")
    return f"{int(version[4:])}/{version[:4]}"


def _number(pattern: re.Pattern[str], label: str, kind: str) -> str:
    match = pattern.match(_collapse(label).lower())
    if match is None:
        raise ValueError(f"not a {kind} number: {label!r}")
    return f"{int(match[1])}{match[2]}"


def chapter_number(label: str) -> str:
    """`3` from `3 luku` or `3 kap.`, `3a` from `3 a luku`."""
    return _number(_CHAPTER, label, "chapter")


def section_key(label: str, chapter: str | None = None) -> SectionKey:
    """`8a` from `8 a §`; `3:12` from `12 §` in chapter `3 luku` (chapter-numbered acts only)."""
    number = _number(_SECTION, label, "section")
    return number if chapter is None else f"{chapter_number(chapter)}:{number}"


class _Validity(DomainModel):
    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _from_before_to(self) -> Self:
        if self.valid_to is not None and not self.valid_from < self.valid_to:
            raise ValueError("valid_from must be before valid_to")
        return self

    def _covers(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day < self.valid_to)


class LegalDocument(Timestamped):
    """One statute; titles and tags from the registry `corpus/statutes.py`."""

    statute_id: StatuteId
    type: StatuteType
    titles: Mapping[Language, NonEmptyText]
    benefit_tags: frozenset[BenefitTag]

    @model_validator(mode="after")
    def _both_titles(self) -> Self:
        if set(self.titles) != set(Language):
            raise ValueError("a statute needs a title in every language")
        return self


class LegalVersion(Timestamped):
    """One fetched consolidated version in one language: what Finlex said, for the audit."""

    document_id: UUID
    language: Language
    version_number: VersionNumber
    date_consolidated: date | None
    source_hash: Sha256Hex
    snapshot_key: NonEmptyText
    fetched_at: AwareDatetime


class LegalSection(Timestamped):
    """A section's stable identity in a statute, across languages and wordings."""

    document_id: UUID
    section_key: SectionKey
    label: NonEmptyText


class SectionVersion(Timestamped, _Validity):
    """One wording of one section in one language. Text and identity never change; validity,
    flags, `superseded_at` and the chapter heading (context, not text) may, when later versions
    arrive (ADR-0020)."""

    section_id: UUID
    language: Language
    original_version: OriginalVersion
    heading: str | None
    chapter_heading: str | None
    subsections: tuple[str, ...]
    content_hash: Sha256Hex
    validity_uncertain: bool = False
    temporary: bool = False
    repealed: bool = False
    # Set when Finlex corrects the text under the same key; the row stays for citations.
    superseded_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _text_unless_repealed(self) -> Self:
        if not self.subsections and not self.repealed:
            raise ValueError("subsections are empty on a section version that isn't repealed")
        return self

    def in_force_on(self, day: date) -> bool:
        return self.superseded_at is None and self._covers(day)


class LocatedSection(DomainModel):
    """A section version with the statute and section it belongs to, as the tools return it."""

    statute_id: StatuteId
    section_key: SectionKey
    label: NonEmptyText
    section_version: SectionVersion


class SectionVersionSource(DomainModel):
    """A consolidated version that contains this section version, with its `eId` there."""

    section_version_id: UUID
    legal_version_id: UUID
    eid: NonEmptyText


class SectionRef(Timestamped):
    """A reference from a section version to a statute, and a section when known. Targets are
    resolved at query time, as of the caller's date (ADR-0021)."""

    from_section_version_id: UUID
    target_statute_id: StatuteId
    target_section_key: SectionKey | None
    target_subsection: PositiveInt | None
    kind: RefKind
    in_corpus: bool

    @model_validator(mode="after")
    def _subsection_needs_section(self) -> Self:
        if self.target_subsection is not None and self.target_section_key is None:
            raise ValueError("a target subsection needs a target section")
        return self


class Chunk(Timestamped):
    """Searchable text of a section version; `tsv` is generated by the database."""

    section_version_id: UUID
    ordinal: NonNegativeInt
    language: Language
    text: NonEmptyText
    content_hash: Sha256Hex
    chunk_format: NonEmptyText
    embedding: tuple[float, ...] | None = None
    # As the gateway reports it; set exactly when there is a vector.
    embed_model: str | None = None

    @model_validator(mode="after")
    def _vector_with_its_model(self) -> Self:
        if (self.embedding is None) != (self.embed_model is None):
            raise ValueError("embedding and embed_model are set together")
        if self.embedding is not None and len(self.embedding) != EMBEDDING_DIMENSIONS:
            raise ValueError(f"an embedding has {EMBEDDING_DIMENSIONS} dimensions")
        return self


class ParameterNotReviewedError(ValueError):
    """A parameter is served only after the owner's review (ADR-0021)."""


class ParameterUnit(StrEnum):
    """`eur`: euros, at most cents; `percent`: per cent, not a ratio; `days`: a count of days."""

    EUR = "eur"
    PERCENT = "percent"
    DAYS = "days"


class ParameterSourceKind(StrEnum):
    CORPUS = "corpus"
    EXTERNAL = "external"


# `housing_allowance.max_costs.group_1.persons_1`: lower-case dotted segments.
ParameterName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")]
# A relative path under evals/fixtures/reference/: no leading slash, no segment starting with a
# dot (so no `..`).
SnapshotPath = Annotated[
    str,
    StringConstraints(
        pattern=r"^[A-Za-z0-9@_-][A-Za-z0-9@._-]*(/[A-Za-z0-9@_-][A-Za-z0-9@._-]*)*$"
    ),
]


class CorpusParameterSource(DomainModel):
    """A parameter written in a corpus section version, as resolved on its `valid_from`."""

    kind: Literal[ParameterSourceKind.CORPUS] = ParameterSourceKind.CORPUS
    section_version_id: UUID


class ExternalParameterSource(DomainModel):
    """A parameter from outside the corpus (a decree, an act not in the registry, Kela's page),
    with the committed snapshot its quote is checked in (ADR-0021 amendment 2026-11-10)."""

    kind: Literal[ParameterSourceKind.EXTERNAL] = ParameterSourceKind.EXTERNAL
    title: NonEmptyText
    url: Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
    # The date the source states ("Sivu päivitetty 26.9.2026"), and the day it was read.
    published: date
    read_on: date
    snapshot: SnapshotPath

    @model_validator(mode="after")
    def _read_after_publication(self) -> Self:
        if self.read_on < self.published:
            raise ValueError("a source is read on or after the day it was published")
        return self


ParameterSource = Annotated[
    CorpusParameterSource | ExternalParameterSource, Field(discriminator="kind")
]


class ServedParameter(_Validity):
    """A reviewed parameter, the only form `get_parameter` returns."""

    name: ParameterName
    value: Decimal
    unit: ParameterUnit
    source: ParameterSource
    source_quote: NonEmptyText
    reviewed_by: NonEmptyText
    reviewed_on: date


class Parameter(Timestamped, _Validity):
    """A number written in a source, with the source and the quote it is written in."""

    name: ParameterName
    value: Decimal
    unit: ParameterUnit
    source: ParameterSource
    source_quote: NonEmptyText
    reviewed_by: NonEmptyText | None
    reviewed_on: date | None
    notes: str | None

    @model_validator(mode="after")
    def _review_complete(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("reviewed_by and reviewed_on are set together")
        return self

    @property
    def reviewed(self) -> bool:
        return self.reviewed_by is not None

    def served(self) -> ServedParameter:
        if self.reviewed_by is None or self.reviewed_on is None:
            raise ParameterNotReviewedError(f"parameter {self.name!r} is not reviewed")
        return ServedParameter(
            name=self.name,
            value=self.value,
            unit=self.unit,
            valid_from=self.valid_from,
            valid_to=self.valid_to,
            source=self.source,
            source_quote=self.source_quote,
            reviewed_by=self.reviewed_by,
            reviewed_on=self.reviewed_on,
        )


class CorpusEvent(DomainModel):
    """One corpus command run; append-only. The input is public, so its hash is plain SHA-256."""

    id: UUID
    command: NonEmptyText
    actor_kind: ActorKind
    actor_id: NonEmptyText
    input_hash: Sha256Hex
    result: Mapping[str, NonNegativeInt] = Field(default_factory=dict)
    correlation_id: UUID
    created_at: AwareDatetime
