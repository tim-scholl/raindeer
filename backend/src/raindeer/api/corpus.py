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
from raindeer.corpus.finlex import page_url, version_url
from raindeer.corpus.statutes import get_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import Language, LegalVersion, LocatedSection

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
