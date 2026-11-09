"""GET /v1/drafts/{id}/export: the user's own draft as DOCX or PDF, stored nowhere (task 7.15,
ADR-0025)."""

from collections.abc import Callable
from io import BytesIO
from uuid import UUID

import httpx
import pypdfium2
import pytest
from docx import Document
from query_support import Seeder, register
from sqlalchemy import text

from raindeer.commands._framework import CommandServices
from raindeer.domain.drafts import DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.statuses import DraftStatus

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
BODY = "VALITUS\n\nVastaanottaja: TEST board\n\nPerustelut\nTEST grounds 7k2q\n"
SWEDISH_BODY = "BESVÄR\n\nMottagare: TEST nämnd\n\nGrunder\nTEST grunder för beslutet\n"


async def _seeded(services: CommandServices, sign_in: Callable[[UUID], None]) -> Seeder:
    user_id = await register(services)
    sign_in(user_id)
    return Seeder(services, user_id)


def _docx_lines(data: bytes) -> list[str]:
    return [paragraph.text for paragraph in Document(BytesIO(data)).paragraphs]


def _pdf_text(data: bytes) -> str:
    pdf = pypdfium2.PdfDocument(data)
    try:
        return " ".join(" ".join(page.get_textpage().get_text_range().split()) for page in pdf)
    finally:
        pdf.close()


async def _stored(services: CommandServices) -> tuple[int, int, list[object]]:
    """Events and drafts counted, and each draft's last change."""
    async with services.session_factory() as session:
        events = (await session.execute(text("SELECT count(*) FROM events"))).scalar_one()
        drafts = (await session.execute(text("SELECT count(*) FROM drafts"))).scalar_one()
        changed = await session.execute(text("SELECT updated_at FROM drafts ORDER BY id"))
        return events, drafts, list(changed.scalars())


async def test_a_docx_of_the_stored_body(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeded(services, sign_in)
    draft = await seed.draft(type=DraftType.APPEAL, body=BODY)

    response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": "docx"})

    assert response.status_code == 200
    assert response.headers["content-type"] == DOCX
    # The type and the export day in Helsinki (the test clock's 29.9.2026), nothing personal.
    assert response.headers["content-disposition"] == (
        'attachment; filename="appeal-2026-09-29.docx"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "\n".join(_docx_lines(response.content)) + "\n" == BODY


async def test_a_pdf_of_a_swedish_letter(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeded(services, sign_in)
    draft = await seed.draft(language=Locale.SV, body=SWEDISH_BODY)

    response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": "pdf"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="reconsideration_request-2026-09-29.pdf"'
    )
    written = _pdf_text(response.content)
    for line in SWEDISH_BODY.splitlines():
        assert line in written
    assert "Upprättad med rAIndeer. Du skickar in brevet själv." in written


@pytest.mark.parametrize("status", [DraftStatus.DRAFTING, DraftStatus.SUBMITTED])
async def test_any_draft_still_in_the_views_exports(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: DraftStatus,
) -> None:
    seed = await _seeded(services, sign_in)
    draft = await seed.draft(status, body=BODY)

    response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": "pdf"})

    assert response.status_code == 200


async def test_nothing_is_stored(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeded(services, sign_in)
    draft = await seed.draft(body=BODY)
    before = await _stored(services)

    for format in ("docx", "pdf"):
        response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": format})
        assert response.status_code == 200

    assert await _stored(services) == before


async def test_another_users_draft_is_404(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    owner = Seeder(services, await register(services))
    draft = await owner.draft(body=BODY)
    sign_in(await register(services))

    response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": "pdf"})

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_a_missing_or_discarded_draft_is_404(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeded(services, sign_in)
    discarded = await seed.draft(DraftStatus.DISCARDED, body=BODY)

    for draft_id in (discarded.id, new_id()):
        response = await client.get(f"/v1/drafts/{draft_id}/export", params={"format": "docx"})
        # Gone from the views, as GET /v1/drafts/{id} (task 7.7).
        assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


@pytest.mark.parametrize("body", [None, ""])
async def test_a_draft_without_a_body_is_409(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    body: str | None,
) -> None:
    seed = await _seeded(services, sign_in)
    # Only a draft written before task 7.10 has no body.
    draft = await seed.draft(body=body)

    response = await client.get(f"/v1/drafts/{draft.id}/export", params={"format": "pdf"})

    assert (response.status_code, response.json()) == (409, {"detail": "no_body"})
