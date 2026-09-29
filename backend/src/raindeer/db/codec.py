"""Canonical JSON: the plaintext of encrypted columns (ADR-0009) and of event payload hashes."""

import json
from typing import Any

from pydantic_core import to_jsonable_python


def to_json_value(value: Any) -> Any:
    """Domain values (models, dates, UUIDs, tuples) as plain JSON types."""
    return to_jsonable_python(value)


def canonical_json(value: Any) -> bytes:
    """UTF-8 JSON with sorted keys and no whitespace, so equal values give equal bytes."""
    return json.dumps(
        to_json_value(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
