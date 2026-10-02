"""The committed backend/openapi.json is the contract for phase 8's generated client."""

import json

from raindeer.api.openapi import OPENAPI_PATH, render_schema


def test_committed_schema_is_up_to_date() -> None:
    committed = OPENAPI_PATH.read_text(encoding="utf-8")
    assert committed == render_schema(), "backend/openapi.json is stale: run `just openapi`"


def test_schema_has_the_command_and_view_routes() -> None:
    schema = json.loads(render_schema())
    assert "/v1/commands/delete_account" in schema["paths"]
    assert "/v1/now" in schema["paths"]
