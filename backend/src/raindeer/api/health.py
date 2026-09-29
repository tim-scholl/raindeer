"""GET /health: liveness plus a database check."""

from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from raindeer.db.engine import database_is_reachable

router = APIRouter()


class HealthStatus(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable"]


@router.get(
    "/health",
    response_model=HealthStatus,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": HealthStatus}},
)
async def get_health(request: Request, response: Response) -> HealthStatus:
    settings = request.app.state.settings
    timeout = settings.database_connect_timeout + 1
    if await database_is_reachable(request.app.state.engine, timeout):
        return HealthStatus(status="ok", database="ok")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthStatus(status="degraded", database="unavailable")
