"""GET /v1/corpus/section-versions/{id} (task 5.10, ADR-0021): one section version's text,
validity and Finlex link, for any signed-in user. Public data: no case file is read. Task 13.2
adds `/versions` (every wording of the section in the language) and `/diff?against=`."""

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


# --- the law's versions and their diff (task 13.2) --------------------------------------------


async def seed_wordings(
    services: CommandServices,
) -> tuple[SectionVersion, SectionVersion, SectionVersion]:
    """938/2014 § 38 in Finnish in three wordings, stored out of date order; the middle one is a
    temporary one."""
    async with services.session_factory() as session, session.begin():
        newest = await seed_section_version(
            session,
            subsections=("TEST summa on 12 euroa.", "TEST toinen momentti."),
            valid_from=date(2026, 2, 1),
        )
        oldest = await seed_section_version(
            session,
            subsections=("TEST summa on 10 euroa.",),
            valid_from=date(2015, 1, 1),
            valid_to=date(2024, 1, 1),
        )
        temporary = await seed_section_version(
            session,
            subsections=("TEST summa on 11 euroa.",),
            valid_from=date(2024, 1, 1),
            valid_to=date(2026, 2, 1),
            temporary=True,
        )
    return oldest, temporary, newest


async def test_the_versions_of_a_section_in_its_language_by_valid_from(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, temporary, newest = await seed_wordings(services)
    async with services.session_factory() as session, session.begin():
        # Other languages and other sections are not part of the list.
        await seed_section_version(session, language=Language.SWE, subsections=("TEST svenska.",))
        await seed_section_version(session, key="39", subsections=("TEST annan paragraf.",))

    response = await client.get(f"/v1/corpus/section-versions/{temporary.id}/versions")

    assert response.status_code == 200
    body = response.json()
    assert (body["statute_id"], body["section_key"], body["label"], body["language"]) == (
        "938/2014",
        "38",
        "38 §",
        "fin",
    )
    assert [v["id"] for v in body["versions"]] == [
        str(oldest.id),
        str(temporary.id),
        str(newest.id),
    ]
    assert body["versions"][1] == {
        "id": str(temporary.id),
        "valid_from": "2024-01-01",
        "valid_to": "2026-02-01",
        "temporary": True,
        "repealed": False,
        "validity_uncertain": False,
        "superseded_at": None,
    }
    assert body["versions"][2]["valid_to"] is None


async def test_the_versions_include_a_superseded_wording_with_its_flag(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, _ = await seed_wordings(services)
    async with services.session_factory() as session, session.begin():
        await CorpusRepository(session).update_section_version(
            oldest.evolve(superseded_at=SEEDED_AT)
        )

    response = await client.get(f"/v1/corpus/section-versions/{oldest.id}/versions")

    first = response.json()["versions"][0]
    assert first["id"] == str(oldest.id)
    assert first["superseded_at"] == SEEDED_AT.isoformat().replace("+00:00", "Z")


async def test_the_diff_runs_from_the_older_wording_to_the_newer_whichever_is_asked_for(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, newest = await seed_wordings(services)
    expected = {
        "older": {
            "id": str(oldest.id),
            "valid_from": "2015-01-01",
            "valid_to": "2024-01-01",
            "temporary": False,
            "repealed": False,
            "validity_uncertain": False,
            "superseded_at": None,
        },
        "newer": {
            "id": str(newest.id),
            "valid_from": "2026-02-01",
            "valid_to": None,
            "temporary": False,
            "repealed": False,
            "validity_uncertain": False,
            "superseded_at": None,
        },
        "statute_id": "938/2014",
        "section_key": "38",
        "label": "38 §",
        "language": "fin",
        "changed": True,
        "heading": [{"kind": "equal", "text": "TEST otsikko"}],
        "subsections": [
            {
                "number": 1,
                "change": "changed",
                "runs": [
                    {"kind": "equal", "text": "TEST summa on "},
                    {"kind": "delete", "text": "10 "},
                    {"kind": "insert", "text": "12 "},
                    {"kind": "equal", "text": "euroa."},
                ],
            },
            {
                "number": 2,
                "change": "added",
                "runs": [{"kind": "insert", "text": "TEST toinen momentti."}],
            },
        ],
    }

    forward = await client.get(
        f"/v1/corpus/section-versions/{newest.id}/diff", params={"against": str(oldest.id)}
    )
    backward = await client.get(
        f"/v1/corpus/section-versions/{oldest.id}/diff", params={"against": str(newest.id)}
    )

    assert forward.status_code == 200
    assert forward.json() == expected
    assert backward.json() == expected


async def test_a_wording_against_itself_is_unchanged(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, _ = await seed_wordings(services)

    response = await client.get(
        f"/v1/corpus/section-versions/{oldest.id}/diff", params={"against": str(oldest.id)}
    )

    assert response.status_code == 200
    assert response.json()["changed"] is False


async def test_a_diff_against_another_section_is_422(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, _ = await seed_wordings(services)
    async with services.session_factory() as session, session.begin():
        other = await seed_section_version(session, key="39", subsections=("TEST annan.",))

    response = await client.get(
        f"/v1/corpus/section-versions/{oldest.id}/diff", params={"against": str(other.id)}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "different_section"}


async def test_a_diff_against_another_language_is_422(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, _ = await seed_wordings(services)
    async with services.session_factory() as session, session.begin():
        swedish = await seed_section_version(
            session, language=Language.SWE, subsections=("TEST svenska.",)
        )

    response = await client.get(
        f"/v1/corpus/section-versions/{oldest.id}/diff", params={"against": str(swedish.id)}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "different_language"}


async def test_a_diff_or_version_list_of_an_unknown_id_is_404(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    oldest, _, _ = await seed_wordings(services)

    unknown_list = await client.get(f"/v1/corpus/section-versions/{new_id()}/versions")
    unknown_base = await client.get(
        f"/v1/corpus/section-versions/{new_id()}/diff", params={"against": str(oldest.id)}
    )
    unknown_other = await client.get(
        f"/v1/corpus/section-versions/{oldest.id}/diff", params={"against": str(new_id())}
    )

    for response in (unknown_list, unknown_base, unknown_other):
        assert response.status_code == 404
        assert response.json() == {"detail": "not_found"}


async def test_a_diff_without_against_is_422(
    sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(new_id())
    response = await client.get(f"/v1/corpus/section-versions/{new_id()}/diff")
    assert response.status_code == 422


async def test_the_new_routes_need_a_principal(app: FastAPI, client: httpx.AsyncClient) -> None:
    app.dependency_overrides.pop(get_principal, None)
    versions = await client.get(f"/v1/corpus/section-versions/{new_id()}/versions")
    diff = await client.get(
        f"/v1/corpus/section-versions/{new_id()}/diff", params={"against": str(new_id())}
    )
    assert (versions.status_code, diff.status_code) == (401, 401)
