"""Handles: the names a model sees for ids during one agent run (ADR-0023 amendment, task 7.6).

Tool results go to the model redacted, and redaction takes some UUIDs for phone numbers (about
2 % of them, measured in task 7.6), so a model would send broken ids back. The model therefore
sees `ref-1`, `ref-2`, … instead: one per id, in the order the run's tools returned them. Its
arguments are mapped back before validation, so it can only name what a tool returned.
"""

import re
from collections.abc import Mapping
from uuid import UUID

from pydantic import BaseModel, JsonValue
from pydantic_core import to_jsonable_python

HANDLE = re.compile(r"ref-[1-9][0-9]*")
# How a What if claim cites an AI estimate written in the same answer (ADR-0033, task 11.4): the
# estimate has no handle yet when the model writes its claims, so it is named by its position in
# the answer's estimates, from 1. Only an estimate that passed its checks is in the evidence.
ESTIMATE_CITE = re.compile(r"estimate-[1-9][0-9]*")
_UUID = re.compile(
    r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.IGNORECASE
)


def estimate_cite(position: int) -> str:
    """The name the estimate at `position` (from 1) of a What if answer is cited by."""
    if position < 1:
        raise ValueError("an estimate's position counts from 1")
    return f"estimate-{position}"


class UnknownHandleError(ValueError):
    """An argument names a handle no tool returned in this run, or an id written out. Carries
    that argument only (a handle or an id, never other text)."""

    def __init__(self, handle: str) -> None:
        super().__init__(f"no object {handle} was returned in this run")
        self.handle = handle


class Handles:
    def __init__(self) -> None:
        self._by_id: dict[UUID, str] = {}
        self._by_handle: dict[str, UUID] = {}

    def handle(self, id: UUID) -> str:
        """The id's handle; a new one the first time the run sees the id."""
        found = self._by_id.get(id)
        if found is None:
            found = f"ref-{len(self._by_id) + 1}"
            self._by_id[id] = found
            self._by_handle[found] = id
        return found

    def resolve(self, handle: str) -> UUID | None:
        return self._by_handle.get(handle)

    def jsonable(self, value: object) -> JsonValue:
        """`value` as JSON data with every UUID in it replaced by its handle."""
        data: JsonValue = to_jsonable_python(self._replace_ids(value))
        return data

    def resolve_arguments(self, value: JsonValue) -> JsonValue:
        """The model's arguments with every handle string replaced by its id.

        Raises UnknownHandleError for a handle this run never gave out, and for an id written
        out: the model names objects by the handles it was given, never otherwise."""
        match value:
            case str() if _UUID.fullmatch(value):
                raise UnknownHandleError(value)
            case str() if HANDLE.fullmatch(value):
                id = self.resolve(value)
                if id is None:
                    raise UnknownHandleError(value)
                return str(id)
            case dict():
                return {key: self.resolve_arguments(item) for key, item in value.items()}
            case list():
                return [self.resolve_arguments(item) for item in value]
            case _:
                return value

    def _replace_ids(self, value: object) -> object:
        match value:
            case UUID():
                return self.handle(value)
            case BaseModel():
                return self._replace_ids(value.model_dump(mode="python"))
            case Mapping():
                return {key: self._replace_ids(item) for key, item in value.items()}
            case list() | tuple():
                return [self._replace_ids(item) for item in value]
            case _:
                return value
