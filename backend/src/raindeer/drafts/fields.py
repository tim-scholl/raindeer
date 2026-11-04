"""What a draft's fields may hold, by its spec (task 7.10, ADR-0025). Pure.

`update_draft_fields` refuses an edit with every problem found, each as a location and an error
type (ADR-0008: never the value). A name the spec doesn't have is located at `fields` only, since
the name is whatever the client sent; a spec field is located by its name.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import JsonValue

from raindeer.domain.drafts import DRAFT_TEXT_LIMIT, DraftFieldKind
from raindeer.drafts.catalog import DraftSpec

_TEXT_KINDS = frozenset({DraftFieldKind.USER_TEXT, DraftFieldKind.DRAFTED})


def _problem(name: str | None, type: str) -> dict[str, Any]:
    return {"loc": ["fields"] if name is None else ["fields", name], "type": type}


def field_problems(
    spec: DraftSpec,
    stored: Mapping[str, JsonValue],
    changed: Mapping[str, str],
    *,
    by_agent: bool,
) -> list[dict[str, Any]]:
    """Every way `changed`, merged into `stored`, breaks the spec; empty if it is accepted.

    The system fills slots. An agent may set only `choice` fields: text reaches a draft through
    the drafter or the user (owner, 2026-11-02). An empty text clears a field, a choice included.
    """
    known = {f.name: f for f in spec.fields}
    problems: list[dict[str, Any]] = []
    if set(changed) - set(known):
        problems.append(_problem(None, "unknown_field"))
    for name, text in changed.items():
        field = known.get(name)
        if field is None:
            continue
        if field.kind is DraftFieldKind.SLOT:
            problems.append(_problem(name, "slot_field"))
        elif by_agent and field.kind is not DraftFieldKind.CHOICE:
            problems.append(_problem(name, "agent_choice_only"))
        elif field.kind in _TEXT_KINDS and len(text) > (field.max_length or 0):
            problems.append(_problem(name, "too_long"))
        elif field.kind is DraftFieldKind.CHOICE and text and text not in spec.choice_codes(field):
            problems.append(_problem(name, "unknown_code"))
    merged = {**stored, **changed}
    total = sum(len(value) for value in merged.values() if isinstance(value, str))
    if total > DRAFT_TEXT_LIMIT:
        problems.append(_problem(None, "total_too_long"))
    return problems
