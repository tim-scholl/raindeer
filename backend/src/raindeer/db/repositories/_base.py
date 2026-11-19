"""Base for case-table repositories: user-scoped queries, encrypted columns, domain models.

Repositories use Core statements on the tables, not ORM objects, so the session's identity map
never hands back a stale or undecrypted row. They never commit; the command does (ADR-0008).
"""

import json
from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType
from typing import Any, ClassVar
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Select, Table, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.codec import canonical_json, to_json_value
from raindeer.domain.base import CaseObject
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import DatePeriod
from raindeer.security.crypto import FieldCipher

# An update never rewrites these, whatever the object passed in says.
_FIXED_COLUMNS = frozenset({"id", "user_id", "created_at"})


class NotFoundError(LookupError):
    """No row with this id for this user; another user's row looks exactly the same."""


class StoredRowError(ValueError):
    """A stored row doesn't validate as its domain model.

    Names the table, the row and the failing fields with Pydantic's error types, never the
    values: Pydantic's own message quotes the input, which here is decrypted case-file data
    (AGENTS.md rule 6)."""


def plain(value: Any) -> Any:
    """A column value for a plaintext column: enums as their value."""
    return value.value if isinstance(value, Enum) else value


class CaseRepository[D: CaseObject]:
    """One case table, bound to one user through that user's field cipher."""

    table: ClassVar[Table]
    model: type[D]
    # Columns whose plaintext is canonical JSON, encrypted with the user's key (ADR-0009).
    encrypted_columns: ClassVar[frozenset[str]] = frozenset()
    # Plaintext JSONB columns.
    json_columns: ClassVar[frozenset[str]] = frozenset()
    # ObjectRef fields stored as `<prefix>_type` and `<prefix>_id`: {field: prefix}.
    ref_columns: ClassVar[Mapping[str, str]] = MappingProxyType({})
    # DatePeriod fields stored as `<prefix>_start` and `<prefix>_end`: {field: prefix}.
    period_columns: ClassVar[Mapping[str, str]] = MappingProxyType({})

    def __init__(self, session: AsyncSession, cipher: FieldCipher) -> None:
        self._session = session
        self._cipher = cipher

    @property
    def user_id(self) -> UUID:
        return self._cipher.user_id

    async def add(self, obj: D) -> None:
        await self._session.execute(insert(self.table).values(self._to_row(obj)))

    async def update(self, obj: D) -> None:
        """Overwrite the stored row with `obj`, except id, user and created_at.

        Raises NotFoundError if this user has no such row."""
        values = {k: v for k, v in self._to_row(obj).items() if k not in _FIXED_COLUMNS}
        result = await self._session.execute(
            update(self.table)
            .where(self.table.c.id == obj.id, self.table.c.user_id == self.user_id)
            .values(values)
            .returning(self.table.c.id)
        )
        if result.first() is None:
            raise NotFoundError(f"no {self.table.name} row {obj.id} for this user")

    async def get(self, id: UUID) -> D | None:
        return await self._one(self._select().where(self.table.c.id == id))

    async def get_for_update(self, id: UUID) -> D | None:
        """Like `get`, and locks the row until the transaction ends (ADR-0008)."""
        return await self._one(self._select().where(self.table.c.id == id).with_for_update())

    async def list(self, *, status: Enum | None = None) -> list[D]:
        """This user's rows in creation order (UUIDv7 ids sort by time)."""
        statement = self._select().order_by(self.table.c.id)
        if status is not None:
            statement = statement.where(self.table.c.status == status.value)
        result = await self._session.execute(statement)
        return [self._to_model(dict(row)) for row in result.mappings()]

    def _select(self) -> Select[Any]:
        return select(self.table).where(self.table.c.user_id == self.user_id)

    async def _one(self, statement: Select[Any]) -> D | None:
        row = (await self._session.execute(statement)).mappings().one_or_none()
        return None if row is None else self._to_model(dict(row))

    def _to_row(self, obj: D) -> dict[str, Any]:
        if obj.user_id != self.user_id:
            raise ValueError(f"{self.table.name} row {obj.id} belongs to another user")
        values: dict[str, Any] = {name: getattr(obj, name) for name in type(obj).model_fields}
        for field, prefix in self.ref_columns.items():
            ref: ObjectRef | None = values.pop(field)
            values[f"{prefix}_type"] = None if ref is None else ref.type.value
            values[f"{prefix}_id"] = None if ref is None else ref.id
        for field, prefix in self.period_columns.items():
            period: DatePeriod | None = values.pop(field)
            values[f"{prefix}_start"] = None if period is None else period.start
            values[f"{prefix}_end"] = None if period is None else period.end
        for column, value in values.items():
            if column in self.encrypted_columns:
                values[column] = None if value is None else self._encrypt(column, obj.id, value)
            elif column in self.json_columns:
                values[column] = to_json_value(value)
            else:
                values[column] = plain(value)
        return values

    def _to_model(self, row: dict[str, Any]) -> D:
        for column in self.encrypted_columns:
            blob = row[column]
            row[column] = None if blob is None else self._decrypt(column, row["id"], blob)
        for field, prefix in self.ref_columns.items():
            ref_type, ref_id = row.pop(f"{prefix}_type"), row.pop(f"{prefix}_id")
            row[field] = None if ref_type is None else {"type": ref_type, "id": ref_id}
        for field, prefix in self.period_columns.items():
            start, end = row.pop(f"{prefix}_start"), row.pop(f"{prefix}_end")
            row[field] = None if start is None else {"start": start, "end": end}
        try:
            return self.model.model_validate(row)
        except ValidationError as error:
            errors = error.errors(include_url=False, include_context=False, include_input=False)
            # Top-level field names only: deeper places can be keys of the stored value.
            problems = sorted({f"{e['loc'][0] if e['loc'] else '-'}: {e['type']}" for e in errors})
        # Raised outside the `except`, so the error carries no `__context__` holding the input.
        raise StoredRowError(
            f"{self.table.name} row {row['id']} does not validate as {self.model.__name__}"
            f" ({'; '.join(problems)})"
        )

    def _encrypt(self, column: str, row_id: UUID, value: Any) -> bytes:
        return self._cipher.encrypt(self.table.name, column, row_id, canonical_json(value))

    def _decrypt(self, column: str, row_id: UUID, blob: bytes) -> Any:
        return json.loads(self._cipher.decrypt(self.table.name, column, row_id, blob))
