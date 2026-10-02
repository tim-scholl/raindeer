"""Request dependencies: the authenticated principal and the command services."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import UserRepository
from raindeer.domain.ids import new_id
from raindeer.security.auth import AuthUnavailableError, InvalidTokenError, TokenValidator

logger = structlog.get_logger(__name__)

# auto_error=False: a missing header gets the same 401 as an invalid token, not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class Principal:
    """The case-file user a request acts for (ADR-0010)."""

    user_id: UUID


def get_command_services(request: Request) -> CommandServices:
    services: CommandServices = request.app.state.command_services
    return services


def get_token_validator(request: Request) -> TokenValidator:
    validator: TokenValidator = request.app.state.token_validator
    return validator


async def get_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    validator: Annotated[TokenValidator, Depends(get_token_validator)],
    services: Annotated[CommandServices, Depends(get_command_services)],
) -> Principal:
    """Validate the bearer token and map its subject to a user, registering it on first sight."""
    if credentials is None:
        raise _unauthorized("not_authenticated", "Bearer")
    try:
        claims = await run_in_threadpool(validator.validate, credentials.credentials)
    except InvalidTokenError as error:
        # The reason code only: tokens and claims are never logged (ADR-0010).
        logger.info("token_rejected", reason=error.reason)
        raise _unauthorized("invalid_token", 'Bearer error="invalid_token"') from None
    except AuthUnavailableError as error:
        logger.warning("token_keys_unavailable", reason=error.reason)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="auth_unavailable"
        ) from None
    return Principal(user_id=await _user_for_subject(services, claims.sub))


async def _user_for_subject(services: CommandServices, sub: str) -> UUID:
    async with services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(sub)
    if user is not None:
        return user.id
    # A racing first request for the same subject makes one of these fail on the unique
    # keycloak_sub; the dispatcher retries it, and the retry replays the winner's result.
    result = await dispatch(
        services,
        "register_user",
        {"keycloak_sub": sub},
        actor=Actor.system("first_sign_in"),
        user_id=None,
        idempotency_key=new_id(),
    )
    (ref,) = result.objects
    return ref.id


def _unauthorized(detail: str, challenge: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": challenge},
    )
