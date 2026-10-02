"""The HTTP client the integration tests act through, and the token key the stub JWKS serves."""

import base64
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx

from auth_support import new_rsa_key, signed_token
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import EventRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Event

TEST_MASTER_KEY = base64.b64encode(b"\x5a" * 32).decode()
KEY = new_rsa_key()


@dataclass
class Api:
    """A client acting for one Keycloak subject, and the services behind the app."""

    client: httpx.AsyncClient
    services: CommandServices
    sub: str
    user_ids: list[UUID] = field(default_factory=list)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {signed_token(KEY, sub=self.sub)}"}

    async def get(self, path: str) -> Any:
        response = await self.client.get(path, headers=self.headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response.json()

    async def command(self, name: str, body: dict[str, Any], key: UUID | None = None) -> Any:
        headers = {**self.headers, "Idempotency-Key": str(key or new_id())}
        response = await self.client.post(f"/v1/commands/{name}", json=body, headers=headers)
        assert response.status_code == 200, (name, response.status_code, response.text)
        return response.json()

    async def events(self, user_id: UUID) -> list[Event]:
        async with self.services.session_factory() as session:
            return await EventRepository(session, user_id).list()
