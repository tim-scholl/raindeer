"""GET /v1/corpus/section-versions/{id} (task 5.10, ADR-0021): one section version's text,
validity and Finlex link, for any signed-in user. Public data: no case file is read."""

from collections.abc import Callable
from datetime import date
from uuid import UUID

import httpx
from fastapi import FastAPI

from corpus_support import SEEDED_AT, seed_document, seed_section_version
from raindeer.api.deps import get_principal
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, LegalVersion, SectionVersion, SectionVersionSource
from raindeer.domain.ids import new_id

API = "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated"


async def seed(services: CommandServices, *versions: str) -> SectionVersion:
    """938/2014 § 38 in Finnish, shown in the consolidated versions `versions`."""
    async with services.session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        document = await seed_document(session)
        section_version = await seed_section_version(
            session,
            subsections=("TEST ensimmäinen momentti.", "TEST toinen momentti."),
            valid_from=date(2015, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        for number in versions:
            legal_version = LegalVersion(
                id=new_id(),
                created_at=SEEDED_AT,
                updated_at=SEEDED_AT,
                document_id=document.id,
                language=Language.FIN,
                version_number=number,
                date_consolidated=None,
                source_hash=f"{int(number):064x}",
                snapshot_key=f"finlex/2014/938/fin@{number}/TEST.xml",
                fetched_at=SEEDED_AT,
            )
            await corpus.add_version(legal_version)
            await corpus.add_source(
                SectionVersionSource(
                    section_version_id=section_version.id,
                    legal_version_id=legal_version.id,
                    eid=f"sec_38__{number}",
                )
            )
    return section_version


async def test_a_section_version_with_its_validity_and_finlex_link(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    version = await seed(services, "20140938", "20240836", "20160001")

    response = await client.get(f"/v1/corpus/section-versions/{version.id}")

    assert response.status_code == 200
    assert response.json() == {
        "id": str(version.id),
        "statute_id": "938/2014",
        "statute_title": "Laki yleisestä asumistuesta",
        "language": "fin",
        "section_key": "38",
        "label": "38 §",
        "heading": "TEST otsikko",
        "chapter_heading": None,
        "subsections": ["TEST ensimmäinen momentti.", "TEST toinen momentti."],
        "valid_from": "2015-01-01",
        "valid_to": "2027-01-01",
        "temporary": False,
        "repealed": False,
        "validity_uncertain": False,
        "superseded_at": None,
        # The newest consolidated version showing the wording.
        "finlex": {
            "version_number": "20240836",
            "eid": "sec_38__20240836",
            "url": f"{API}/2014/938/fin@20240836",
            # finlex.fi has no page per version, so a person reads today's text (task 9.6).
            "page_url": "https://www.finlex.fi/fi/lainsaadanto/2014/938#sec_38__20240836",
        },
    }


async def test_the_enacted_text_links_to_finlex_without_a_version(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    version = await seed(services, "20140938")
    response = await client.get(f"/v1/corpus/section-versions/{version.id}")
    assert response.json()["finlex"]["url"] == f"{API}/2014/938/fin@"


async def test_a_superseded_section_version_is_still_served_for_its_citations(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    version = await seed(services)
    async with services.session_factory() as session, session.begin():
        await CorpusRepository(session).update_section_version(
            version.evolve(superseded_at=SEEDED_AT)
        )

    response = await client.get(f"/v1/corpus/section-versions/{version.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["superseded_at"] == SEEDED_AT.isoformat().replace("+00:00", "Z")
    assert body["finlex"] is None


async def test_an_unknown_section_version_is_404(
    sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    response = await client.get(f"/v1/corpus/section-versions/{new_id()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


async def test_a_request_without_a_principal_is_401(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.dependency_overrides.pop(get_principal, None)
    response = await client.get(f"/v1/corpus/section-versions/{new_id()}")
    assert response.status_code == 401
