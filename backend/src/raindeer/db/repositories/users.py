"""Users, wrapped data keys and events: tables without user-key encryption.

They have no field cipher: `register_user` creates the key, and the tombstone's
`delete_account` event is written after the key is gone (ADR-0009).
"""

import builtins
from typing import Any
from uuid import UUID

from sqlalchemy import Select, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.codec import to_json_value
from raindeer.db.models import Base
from raindeer.db.repositories._base import NotFoundError, plain
from raindeer.domain.models import Event, User
from raindeer.domain.refs import ObjectType
from raindeer.security.keys import WrappedDataKey

_users = Base.metadata.tables["users"]
_user_keys = Base.metadata.tables["user_keys"]
_events = Base.metadata.tables["events"]


class UserRepository:
    """Users by id or Keycloak subject. A user row is its own scope: queries filter by `id`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, user: User) -> None:
        await self._session.execute(insert(_users).values(_user_row(user)))

    async def update(self, user: User) -> None:
        """Overwrite the stored user with `user`, except id and created_at."""
        values = {k: v for k, v in _user_row(user).items() if k not in {"id", "created_at"}}
        result = await self._session.execute(
            update(_users).where(_users.c.id == user.id).values(values).returning(_users.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no user {user.id}")

    async def get(self, id: UUID) -> User | None:
        return await self._one(select(_users).where(_users.c.id == id))

    async def get_for_update(self, id: UUID) -> User | None:
        # FOR NO KEY UPDATE: holders exclude each other, but inserts of rows that reference the
        # user (which take a key-share lock on it) neither wait for this lock nor block it.
        statement = select(_users).where(_users.c.id == id).with_for_update(key_share=True)
        return await self._one(statement)

    async def get_for_key_update(self, id: UUID) -> User | None:
        """Like `get_for_update`, but FOR UPDATE: also waits for transactions that inserted a
        row referencing the user (their foreign key check holds FOR KEY SHARE on it)."""
        statement = select(_users).where(_users.c.id == id).with_for_update()
        return await self._one(statement)

    async def get_for_share(self, id: UUID) -> User | None:
        """Like `get`; this user's commands wait for the transaction to end (FOR SHARE conflicts
        with their user lock), so later reads see no command half-applied."""
        statement = select(_users).where(_users.c.id == id).with_for_update(read=True)
        return await self._one(statement)

    async def get_by_keycloak_sub(self, keycloak_sub: str) -> User | None:
        return await self._one(select(_users).where(_users.c.keycloak_sub == keycloak_sub))

    async def _one(self, statement: Select[Any]) -> User | None:
        row = (await self._session.execute(statement)).mappings().one_or_none()
        return None if row is None else User.model_validate(dict(row))


def _user_row(user: User) -> dict[str, Any]:
    return {name: plain(getattr(user, name)) for name in User.model_fields}


class UserKeyRepository:
    """The wrapped data key per user; unwrapping is the key provider's job."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, user_id: UUID, key: WrappedDataKey) -> None:
        await self._session.execute(
            insert(_user_keys).values(
                user_id=user_id, wrapped_dek=key.wrapped, key_version=key.key_version
            )
        )

    async def get(self, user_id: UUID) -> WrappedDataKey | None:
        result = await self._session.execute(
            select(_user_keys.c.wrapped_dek, _user_keys.c.key_version).where(
                _user_keys.c.user_id == user_id
            )
        )
        row = result.one_or_none()
        return None if row is None else WrappedDataKey(row.wrapped_dek, row.key_version)


class EventRepository:
    """One user's events. Append-only: there is no update (ADR-0008)."""

    def __init__(self, session: AsyncSession, user_id: UUID) -> None:
        self._session = session
        self._user_id = user_id

    async def add(self, event: Event) -> None:
        if event.user_id != self._user_id:
            raise ValueError(f"event {event.id} belongs to another user")
        values = {name: plain(getattr(event, name)) for name in Event.model_fields}
        values["result"] = to_json_value(event.result)
        await self._session.execute(insert(_events).values(values))

    async def get(self, id: UUID) -> Event | None:
        return await self._one(self._select().where(_events.c.id == id))

    async def get_by_idempotency_key(self, command: str, idempotency_key: UUID) -> Event | None:
        return await self._one(
            self._select().where(
                _events.c.command == command, _events.c.idempotency_key == idempotency_key
            )
        )

    async def list(self) -> list[Event]:
        """This user's events in creation order."""
        return await self._all(self._select().order_by(_events.c.id))

    # `builtins.list`: inside the class, `list` is the method above.
    async def list_about(self, type: ObjectType, id: UUID) -> builtins.list[Event]:
        """This user's events whose result lists the object, in creation order."""
        about = {"type": type.value, "id": str(id)}
        statement = self._select().where(_events.c.result.contains([about]))
        return await self._all(statement.order_by(_events.c.id))

    def _select(self) -> Select[Any]:
        return select(_events).where(_events.c.user_id == self._user_id)

    async def _one(self, statement: Select[Any]) -> Event | None:
        row = (await self._session.execute(statement)).mappings().one_or_none()
        return None if row is None else Event.model_validate(dict(row))

    async def _all(self, statement: Select[Any]) -> builtins.list[Event]:
        result = await self._session.execute(statement)
        return [Event.model_validate(dict(row)) for row in result.mappings()]
