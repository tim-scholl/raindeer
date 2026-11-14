"""POST /v1/commands/<name>: the uniform write endpoint (ADR-0008).

One route per command a user may call, each with its typed input model, so the OpenAPI schema
(and the generated frontend client) knows every command's input. System-only and unknown
commands have no route and get 404. `export_case_file` also returns the export bundle, read
after the command has recorded the export (ADR-0008).
"""

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandError,
    CommandResult,
    CommandServices,
    CommandSpec,
    IdempotencyConflictError,
    InvalidInputError,
    LifeEventNotStartedError,
    NotImplementedYetError,
    ObjectNotFoundError,
    ProposalOutdatedError,
    Registry,
    StaleScenarioError,
    TransitionNotAllowedError,
    UnknownCommandError,
    dispatch,
)
from raindeer.queries._view import ViewNotFoundError, open_view
from raindeer.queries.export import ExportResult, load_export
from raindeer.storage import StorageError

logger = structlog.get_logger(__name__)

EXPORT_COMMAND = "export_case_file"
# User commands with a route of their own: register_document runs only after its file was
# stored (`POST /v1/uploads`), and post_chat_message only as the start of a chat turn
# (`POST /v1/chat`), so neither has a route that takes the input alone.
OWN_ROUTE_COMMANDS = frozenset({"register_document", "post_chat_message"})

ERROR_STATUS: dict[type[CommandError], int] = {
    UnknownCommandError: status.HTTP_404_NOT_FOUND,
    InvalidInputError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ActorNotPermittedError: status.HTTP_403_FORBIDDEN,
    ObjectNotFoundError: status.HTTP_404_NOT_FOUND,
    TransitionNotAllowedError: status.HTTP_409_CONFLICT,
    IdempotencyConflictError: status.HTTP_409_CONFLICT,
    ProposalOutdatedError: status.HTTP_409_CONFLICT,
    LifeEventNotStartedError: status.HTTP_409_CONFLICT,
    StaleScenarioError: status.HTTP_409_CONFLICT,
    NotImplementedYetError: status.HTTP_501_NOT_IMPLEMENTED,
}

_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"},
    status.HTTP_403_FORBIDDEN: {"description": "Actor not permitted"},
    status.HTTP_404_NOT_FOUND: {"description": "Object missing or owned by another user"},
    status.HTTP_409_CONFLICT: {
        "description": (
            "Invalid transition, idempotency conflict, an outdated proposal, or a life event "
            "not started yet or with a change in a past month"
        )
    },
}


# For routes published before their task lands (ADR-0023); dropped from a route when it does.
NOT_IMPLEMENTED_RESPONSE: dict[int | str, dict[str, Any]] = {
    status.HTTP_501_NOT_IMPLEMENTED: {"description": "not_implemented: its task hasn't landed"},
}


def error_status(error: CommandError) -> int:
    """The HTTP status for `error`, also for subclasses of the mapped classes."""
    for cls in type(error).__mro__:
        if cls in ERROR_STATUS:
            return ERROR_STATUS[cls]
    raise TypeError(f"no HTTP status for {type(error).__name__}")


def build_router(registry: Registry) -> APIRouter:
    router = APIRouter(prefix="/v1/commands", tags=["commands"])
    for spec in registry:
        if spec.http_routable and spec.name not in OWN_ROUTE_COMMANDS:
            export = spec.name == EXPORT_COMMAND
            router.add_api_route(
                f"/{spec.name}",
                _export_endpoint(spec) if export else _endpoint(spec),
                methods=["POST"],
                response_model=ExportResult if export else CommandResult,
                name=spec.name,
                operation_id=spec.name,
                responses=_ERROR_RESPONSES,
            )
    return router


def _endpoint(spec: CommandSpec[Any]) -> Callable[..., Awaitable[CommandResult]]:
    input_type = spec.input

    async def run_command(
        body: input_type,  # type: ignore[valid-type]  # the command's own input model
        idempotency_key: Annotated[UUID, Header()],
        principal: Annotated[Principal, Depends(get_principal)],
        services: Annotated[CommandServices, Depends(get_command_services)],
    ) -> CommandResult:
        return await _dispatch(spec, body, idempotency_key, principal, services)

    return run_command


def _export_endpoint(spec: CommandSpec[Any]) -> Callable[..., Awaitable[ExportResult]]:
    input_type = spec.input

    async def export_case_file(
        body: input_type,  # type: ignore[valid-type]  # the command's own input model
        idempotency_key: Annotated[UUID, Header()],
        principal: Annotated[Principal, Depends(get_principal)],
        services: Annotated[CommandServices, Depends(get_command_services)],
    ) -> ExportResult:
        result = await _dispatch(spec, body, idempotency_key, principal, services)
        # Also on a replay: the bundle is never stored, so it shows the case file as it is now.
        try:
            async with open_view(services, principal.user_id) as ctx:
                bundle = await load_export(
                    ctx, exported_at=services.clock.now(), store=services.document_store
                )
        except ViewNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found") from None
        except StorageError as error:
            logger.warning("export_files_unavailable", error=type(error).__name__)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, detail="storage_unavailable"
            ) from None
        return ExportResult(event_id=result.event_id, replayed=result.replayed, bundle=bundle)

    return export_case_file


async def _dispatch(
    spec: CommandSpec[Any],
    body: Any,
    idempotency_key: UUID,
    principal: Principal,
    services: CommandServices,
) -> CommandResult:
    try:
        return await dispatch(
            services,
            spec.name,
            body,
            actor=Actor.user(principal.user_id),
            user_id=principal.user_id,
            idempotency_key=idempotency_key,
        )
    except InvalidInputError as error:
        # A handler found the input invalid against stored state (e.g. a value that doesn't
        # fit the fact's key): the same body as a 422 from validating the request.
        detail = [{"loc": ["body", *e["loc"]], "type": e["type"]} for e in error.errors]
        raise HTTPException(error_status(error), detail=detail) from None
    except CommandError as error:
        raise HTTPException(error_status(error), detail=error.code) from None


async def command_error(request: Request, error: Exception) -> JSONResponse:
    """A command error raised by a route outside dispatch, e.g. `not_implemented`."""
    assert isinstance(error, CommandError)
    return JSONResponse(status_code=error_status(error), content={"detail": error.code})


async def request_validation_error(request: Request, error: Exception) -> JSONResponse:
    """422 with where and what kind of problem, never the submitted value (AGENTS.md rule 6)."""
    assert isinstance(error, RequestValidationError)
    detail = [{"loc": list(e["loc"]), "type": e["type"]} for e in error.errors()]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": detail}
    )
