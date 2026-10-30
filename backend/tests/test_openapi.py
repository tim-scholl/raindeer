"""The committed backend/openapi.json is the contract for phase 8's generated client."""

import json
import re

import pytest

from raindeer.api.app import readable_component_names
from raindeer.api.openapi import OPENAPI_PATH, render_schema


def test_committed_schema_is_up_to_date() -> None:
    committed = OPENAPI_PATH.read_text(encoding="utf-8")
    assert committed == render_schema(), "backend/openapi.json is stale: run `just openapi`"


def test_schema_has_the_command_and_view_routes() -> None:
    schema = json.loads(render_schema())
    assert "/v1/commands/delete_account" in schema["paths"]
    assert "/v1/now" in schema["paths"]


def test_component_names_are_readable() -> None:
    # Generated client types are named after them (task 8.1).
    names = json.loads(render_schema())["components"]["schemas"]
    assert {"SourcedDate", "Money", "MoneyInput", "DatePeriod", "DatePeriodInput"} <= set(names)
    awkward = [n for n in names if "_" in n or n.endswith(("-Input", "-Output"))]
    assert awkward == []


def test_renamed_refs_resolve() -> None:
    text = render_schema()
    schema = json.loads(text)
    refs = set(re.findall(r'"#/components/schemas/([^"]+)"', text))
    assert refs <= set(schema["components"]["schemas"])


def test_a_rename_onto_an_existing_name_is_refused() -> None:
    schema = {"components": {"schemas": {"Money": {}, "Money-Output": {}}}}
    with pytest.raises(ValueError, match="Money"):
        readable_component_names(schema)
