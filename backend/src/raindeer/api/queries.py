"""GET /v1/<view>: view-shaped reads for the signed-in user (implementation plan, Endpoints).

Each request reads in one transaction with the user's key; another user's object is a 404,
the same as a missing one.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import CommandServices
from raindeer.commands._scenarios import ScenarioRequest, ScenarioRequestError
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType
from raindeer.engines.deadlines.calendar import FIRST_YEAR, LAST_YEAR
from raindeer.queries._view import ViewContext, ViewNotFoundError, open_view
from raindeer.queries.benefits import BenefitsView, load_benefits
from raindeer.queries.catalog import CatalogView
from raindeer.queries.decisions import DecisionDetail, load_decision
from raindeer.queries.documents import (
    DocumentDetail,
    DocumentsView,
    load_document,
    load_document_file,
    load_documents,
)
from raindeer.queries.drafts import DraftDetail, DraftsView, load_draft, load_drafts
from raindeer.queries.explanations import ExplanationView, load_explanation
from raindeer.queries.file import FileView, load_file
from raindeer.queries.lineage import LineageView, load_lineage
from raindeer.queries.me import MeView, load_me
from raindeer.queries.now import NowView, load_now
from raindeer.queries.provenance import ProvenanceView, load_provenance
from raindeer.queries.scenarios import (
    ScenarioDetail,
    ScenarioResultView,
    ScenariosView,
    load_scenario,
    load_scenarios,
    preview_scenario,
)
from raindeer.queries.study_aid import (
    StudyAidPreviewRequest,
    StudyAidRequestError,
    StudyAidView,
    load_study_aid,
    preview_study_aid,
)
from raindeer.queries.timeline import TimelineView, load_timeline
from raindeer.storage import StorageError

logger = structlog.get_logger(__name__)

_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
}
_DETAIL_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_RESPONSES,
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
}

router = APIRouter(prefix="/v1", tags=["views"], responses=_RESPONSES)

Signed_in = Annotated[Principal, Depends(get_principal)]
Services = Annotated[CommandServices, Depends(get_command_services)]


@asynccontextmanager
async def _view(services: CommandServices, principal: Principal) -> AsyncIterator[ViewContext]:
    try:
        async with open_view(services, principal.user_id) as ctx:
            yield ctx
    except ViewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None


@router.get("/now", operation_id="get_now")
async def get_now(principal: Signed_in, services: Services) -> NowView:
    async with _view(services, principal) as ctx:
        return await load_now(ctx)


@router.get("/benefits", operation_id="get_benefits")
async def get_benefits(principal: Signed_in, services: Services) -> BenefitsView:
    async with _view(services, principal) as ctx:
        return await load_benefits(ctx)


@router.get(
    "/benefits/{benefit_id}/lineage",
    operation_id="get_benefit_lineage",
    responses=_DETAIL_RESPONSES,
)
async def get_benefit_lineage(
    benefit_id: UUID, principal: Signed_in, services: Services
) -> LineageView:
    async with _view(services, principal) as ctx:
        return await load_lineage(ctx, benefit_id)


@router.get("/timeline", operation_id="get_timeline")
async def get_timeline(principal: Signed_in, services: Services) -> TimelineView:
    async with _view(services, principal) as ctx:
        return await load_timeline(ctx)


@router.get("/documents", operation_id="list_documents")
async def list_documents(principal: Signed_in, services: Services) -> DocumentsView:
    async with _view(services, principal) as ctx:
        return await load_documents(ctx)


@router.get("/documents/{document_id}", operation_id="get_document", responses=_DETAIL_RESPONSES)
async def get_document(
    document_id: UUID, principal: Signed_in, services: Services
) -> DocumentDetail:
    async with _view(services, principal) as ctx:
        return await load_document(ctx, document_id)


_FILE_EXTENSIONS = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}


@router.get(
    "/documents/{document_id}/file",
    operation_id="get_document_file",
    response_class=Response,
    responses={
        **_DETAIL_RESPONSES,
        status.HTTP_200_OK: {
            "description": "The original file",
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in _FILE_EXTENSIONS
            },
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "storage_unavailable"},
    },
)
async def get_document_file(
    document_id: UUID,
    principal: Signed_in,
    services: Services,
    disposition: Literal["inline"] | None = None,
) -> Response:
    try:
        async with _view(services, principal) as ctx:
            file = await load_document_file(ctx, services.document_store, document_id)
    except StorageError as error:
        logger.warning("document_file_unavailable", error=type(error).__name__)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="storage_unavailable"
        ) from None
    # The original name isn't stored (ADR-0015); the download is named by the id.
    name = f"document-{file.document_id}{_FILE_EXTENSIONS.get(file.mime, '')}"
    # Inline for the document's page, which shows the original (task 10.16); a download otherwise.
    shown = disposition or "attachment"
    return Response(
        content=file.data,
        media_type=file.mime,
        headers={
            "Content-Disposition": f'{shown}; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/decisions/{decision_id}", operation_id="get_decision", responses=_DETAIL_RESPONSES)
async def get_decision(
    decision_id: UUID, principal: Signed_in, services: Services
) -> DecisionDetail:
    async with _view(services, principal) as ctx:
        return await load_decision(ctx, decision_id)


@router.get(
    "/decisions/{decision_id}/explanation",
    operation_id="get_explanation",
    responses=_DETAIL_RESPONSES,
)
async def get_explanation(
    decision_id: UUID, locale: Locale, principal: Signed_in, services: Services
) -> ExplanationView:
    # `locale` is the UI's, as in request_explanation (ADR-0024).
    async with _view(services, principal) as ctx:
        return await load_explanation(ctx, decision_id, locale)


@router.get("/scenarios", operation_id="list_scenarios")
async def list_scenarios(principal: Signed_in, services: Services) -> ScenariosView:
    async with _view(services, principal) as ctx:
        return await load_scenarios(ctx)


@router.post(
    "/scenarios/preview",
    operation_id="preview_scenario",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "An input the scenario's spec refuses, named in `loc`"
        }
    },
)
async def post_scenario_preview(
    body: ScenarioRequest, principal: Signed_in, services: Services
) -> ScenarioResultView:
    """A scenario computed from its inputs, stored nowhere and without an event (ADR-0029): a
    read with a body, for the What if form's live result."""
    async with _view(services, principal) as ctx:
        try:
            return await preview_scenario(ctx, body)
        except ScenarioRequestError as error:
            detail = [{"loc": ["body", *error.loc], "type": error.type}]
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail) from None


@router.get("/scenarios/{scenario_id}", operation_id="get_scenario", responses=_DETAIL_RESPONSES)
async def get_scenario(
    scenario_id: UUID, principal: Signed_in, services: Services
) -> ScenarioDetail:
    async with _view(services, principal) as ctx:
        return await load_scenario(ctx, scenario_id)


@router.get("/study-aid", operation_id="get_study_aid")
async def get_study_aid(
    principal: Signed_in,
    services: Services,
    year: Annotated[int | None, Query(ge=FIRST_YEAR, le=LAST_YEAR - 1)] = None,
) -> StudyAidView:
    """The study grant's income limit for a calendar year (this year by default): `applies` is
    false unless the user is a student (ADR-0034)."""
    async with _view(services, principal) as ctx:
        return await load_study_aid(ctx, year)


@router.post(
    "/study-aid/preview",
    operation_id="preview_study_aid",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "A month given up without aid, or pay no month would use, named in `loc`"
        }
    },
)
async def post_study_aid_preview(
    body: StudyAidPreviewRequest, principal: Signed_in, services: Services
) -> StudyAidView:
    """The year as it would be with the expected pay for the estimated months and the months
    given up, stored nowhere and without an event (a read with a body, like the scenario
    preview)."""
    async with _view(services, principal) as ctx:
        try:
            return await preview_study_aid(ctx, body)
        except StudyAidRequestError as error:
            detail = [{"loc": ["body", *error.loc], "type": error.type}]
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail) from None


@router.get("/drafts", operation_id="list_drafts")
async def list_drafts(principal: Signed_in, services: Services) -> DraftsView:
    async with _view(services, principal) as ctx:
        return await load_drafts(ctx)


@router.get("/drafts/{draft_id}", operation_id="get_draft", responses=_DETAIL_RESPONSES)
async def get_draft(draft_id: UUID, principal: Signed_in, services: Services) -> DraftDetail:
    async with _view(services, principal) as ctx:
        return await load_draft(ctx, draft_id)


@router.get("/file", operation_id="get_file")
async def get_file(principal: Signed_in, services: Services) -> FileView:
    async with _view(services, principal) as ctx:
        return await load_file(ctx)


@router.get(
    "/provenance/{object_type}/{object_id}",
    operation_id="get_provenance",
    responses=_DETAIL_RESPONSES,
)
async def get_provenance(
    object_type: ObjectType, object_id: UUID, principal: Signed_in, services: Services
) -> ProvenanceView:
    async with _view(services, principal) as ctx:
        return await load_provenance(ctx, object_type, object_id)


@router.get("/catalog", operation_id="get_catalog")
async def get_catalog(_: Signed_in, request: Request) -> CatalogView:
    # Loaded and checked once at startup (create_app).
    catalog: CatalogView = request.app.state.catalog
    return catalog


@router.get("/me", operation_id="get_me")
async def get_me(principal: Signed_in, services: Services, request: Request) -> MeView:
    catalog: CatalogView = request.app.state.catalog
    async with _view(services, principal) as ctx:
        return await load_me(ctx, principal.user_id, catalog.onboarding)
