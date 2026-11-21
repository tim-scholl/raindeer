"""GET /v1/corpus/...: the legal corpus, public data for any signed-in user (ADR-0021).

Nothing here reads a case file or a user's key; a decision view's citation ids resolve through
`/v1/corpus/section-versions/{id}`. Superseded wordings are served too, since citations keep
pointing at them.
"""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import AwareDatetime

from raindeer.api.deps import get_command_services, get_principal
from raindeer.commands._framework import CommandServices
from raindeer.corpus.diff import SectionDiff, diff_wordings
from raindeer.corpus.finlex import page_url, version_url
from raindeer.corpus.statutes import get_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import Language, LegalVersion, LocatedSection, SectionVersion

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
}

router = APIRouter(
    prefix="/v1/corpus",
    tags=["corpus"],
    responses=_RESPONSES,
    dependencies=[Depends(get_principal)],
)

Services = Annotated[CommandServices, Depends(get_command_services)]


class FinlexLink(DomainModel):
    """The newest consolidated version showing the wording: `url` in Finlex's open data API (the
    stored source), `page_url` the statute's page on finlex.fi, which shows today's text."""

    version_number: str
    eid: str
    url: str
    page_url: str


class SectionVersionDetail(DomainModel):
    id: UUID
    statute_id: str
    statute_title: str
    language: Language
    section_key: str
    label: str
    heading: str | None
    chapter_heading: str | None
    subsections: list[str]
    valid_from: date
    valid_to: date | None
    temporary: bool
    repealed: bool
    validity_uncertain: bool
    superseded_at: AwareDatetime | None
    finlex: FinlexLink | None


@router.get(
    "/section-versions/{section_version_id}",
    operation_id="get_section_version",
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such section version"}},
)
async def get_section_version(section_version_id: UUID, services: Services) -> SectionVersionDetail:
    async with services.session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        located = (await corpus.located([section_version_id])).get(section_version_id)
        if located is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
        source = await corpus.newest_source(section_version_id)
    return _detail(located, source)


class SectionVersionSummary(DomainModel):
    """One wording of a section: when it applies and how sure the corpus is."""

    id: UUID
    valid_from: date
    valid_to: date | None
    temporary: bool
    repealed: bool
    validity_uncertain: bool
    superseded_at: AwareDatetime | None


class SectionVersions(DomainModel):
    """Every wording of one section in one language, oldest first (task 13.2)."""

    statute_id: str
    section_key: str
    label: str
    language: Language
    versions: list[SectionVersionSummary]


class SectionVersionDiff(SectionDiff):
    """The word-level difference from the older of two wordings of a section to the newer, by
    `valid_from`: `delete` is what the newer one no longer says, `insert` what it adds."""

    statute_id: str
    section_key: str
    label: str
    language: Language
    older: SectionVersionSummary
    newer: SectionVersionSummary


@router.get(
    "/section-versions/{section_version_id}/versions",
    operation_id="list_section_versions",
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such section version"}},
)
async def list_section_versions(section_version_id: UUID, services: Services) -> SectionVersions:
    async with services.session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        located = (await corpus.located([section_version_id])).get(section_version_id)
        if located is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
        version = located.section_version
        wordings = await corpus.versions_of_section(version.section_id, version.language)
    return SectionVersions(
        statute_id=located.statute_id,
        section_key=located.section_key,
        label=located.label,
        language=version.language,
        versions=[_summary(wording) for wording in wordings],
    )


@router.get(
    "/section-versions/{section_version_id}/diff",
    operation_id="get_section_version_diff",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "No such section version"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "The other version is of another section or another language"
        },
    },
)
async def get_section_version_diff(
    section_version_id: UUID, against: UUID, services: Services
) -> SectionVersionDiff:
    async with services.session_factory() as session, session.begin():
        found = await CorpusRepository(session).located([section_version_id, against])
    this, other = found.get(section_version_id), found.get(against)
    if this is None or other is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    if this.section_version.section_id != other.section_version.section_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="different_section")
    if this.section_version.language != other.section_version.language:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="different_language")
    older, newer = sorted(
        (this.section_version, other.section_version), key=lambda v: (v.valid_from, v.id)
    )
    diff = diff_wordings(older.heading, older.subsections, newer.heading, newer.subsections)
    return SectionVersionDiff(
        statute_id=this.statute_id,
        section_key=this.section_key,
        label=this.label,
        language=this.section_version.language,
        older=_summary(older),
        newer=_summary(newer),
        heading=diff.heading,
        subsections=diff.subsections,
        changed=diff.changed,
    )


def _summary(version: SectionVersion) -> SectionVersionSummary:
    return SectionVersionSummary(
        id=version.id,
        valid_from=version.valid_from,
        valid_to=version.valid_to,
        temporary=version.temporary,
        repealed=version.repealed,
        validity_uncertain=version.validity_uncertain,
        superseded_at=version.superseded_at,
    )


def _detail(
    located: LocatedSection, source: tuple[LegalVersion, str] | None
) -> SectionVersionDetail:
    version = located.section_version
    finlex = None
    if source is not None:
        legal_version, eid = source
        finlex = FinlexLink(
            version_number=legal_version.version_number,
            eid=eid,
            url=version_url(located.statute_id, version.language, legal_version.version_number),
            page_url=page_url(located.statute_id, version.language, eid),
        )
    return SectionVersionDetail(
        id=version.id,
        statute_id=located.statute_id,
        statute_title=get_statute(located.statute_id).titles[version.language],
        language=version.language,
        section_key=located.section_key,
        label=located.label,
        heading=version.heading,
        chapter_heading=version.chapter_heading,
        subsections=list(version.subsections),
        valid_from=version.valid_from,
        valid_to=version.valid_to,
        temporary=version.temporary,
        repealed=version.repealed,
        validity_uncertain=version.validity_uncertain,
        superseded_at=version.superseded_at,
        finlex=finlex,
    )
