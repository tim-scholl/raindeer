"""GET /v1/drafts/{id}/export: a draft as DOCX or PDF (ADR-0025, task 7.15).

The export writes the stored body in its spec's layout on request and stores nothing; the file is
named by the draft type and the export day, never by personal data. A discarded draft is gone
from the views, so it is a 404 here too; a draft with no body (written before task 7.10) has
nothing to export (409 `no_body`).
"""

from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import CommandServices
from raindeer.drafts.catalog import draft_specs
from raindeer.drafts.export import export_name, letter_docx, letter_pdf
from raindeer.queries._view import ViewNotFoundError, open_view
from raindeer.queries.drafts import load_draft_export

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
}

router = APIRouter(prefix="/v1/drafts", tags=["views"], responses=_RESPONSES)

Signed_in = Annotated[Principal, Depends(get_principal)]
Services = Annotated[CommandServices, Depends(get_command_services)]


class ExportFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"


EXPORT_MIME = {
    ExportFormat.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ExportFormat.PDF: "application/pdf",
}
_WRITERS = {ExportFormat.DOCX: letter_docx, ExportFormat.PDF: letter_pdf}


@router.get(
    "/{draft_id}/export",
    operation_id="export_draft",
    response_class=Response,
    responses={
        status.HTTP_200_OK: {
            "description": "The letter as an attachment",
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in EXPORT_MIME.values()
            },
        },
        status.HTTP_409_CONFLICT: {"description": "no_body: the draft has no letter to export"},
    },
)
async def export_draft(
    draft_id: UUID, format: ExportFormat, principal: Signed_in, services: Services
) -> Response:
    try:
        async with open_view(services, principal.user_id) as ctx:
            draft = await load_draft_export(ctx, draft_id)
            today = ctx.today
    except ViewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None
    if not draft.body:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="no_body")
    # A few milliseconds for a letter, so it is written in the request.
    data = _WRITERS[format](draft.body, draft_specs().get(draft.type), draft.language)
    name = export_name(draft.type, today, format.value)
    return Response(
        content=data,
        media_type=EXPORT_MIME[format],
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
