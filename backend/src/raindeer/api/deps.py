"""Request dependencies: the authenticated principal and the command services."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request, status

from raindeer.commands._framework import CommandServices


@dataclass(frozen=True, slots=True)
class Principal:
    """The case-file user a request acts for (ADR-0010)."""

    user_id: UUID


async def get_principal() -> Principal:
    """No request is authenticated until task 1.5 validates Keycloak tokens here.

    Tests override this dependency with a fixed principal.
    """
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not_authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_command_services(request: Request) -> CommandServices:
    services: CommandServices = request.app.state.command_services
    return services
