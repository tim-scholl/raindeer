"""GET /v1/drafts/{id}/export: a draft as DOCX or PDF (ADR-0025).

The export renders the stored body on request and stores nothing; the file is named by the draft
type and date, never by personal data. The export's contract is published in task 7.1; it lands
in task 7.15 and answers `not_implemented` until then.
"""

from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from raindeer.api.commands import NOT_IMPLEMENTED_RESPONSE
from raindeer.api.deps import Principal, get_principal
from raindeer.commands._framework import NotImplementedYetError

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
    **NOT_IMPLEMENTED_RESPONSE,
}

router = APIRouter(prefix="/v1/drafts", tags=["views"], responses=_RESPONSES)

Signed_in = Annotated[Principal, Depends(get_principal)]


class ExportFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"


EXPORT_MIME = {
    ExportFormat.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ExportFormat.PDF: "application/pdf",
}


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
    },
)
async def export_draft(draft_id: UUID, format: ExportFormat, _: Signed_in) -> Response:
    raise NotImplementedYetError("GET /v1/drafts/{id}/export lands in task 7.15")
