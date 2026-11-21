"""Every view endpoint: authentication, an empty case file, isolation between users, and typed
response schemas."""

import base64
import dataclasses
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel
from query_support import TODAY, register, seed_case

from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services, get_principal
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices
from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.queries._view import UserAction

LIST_PATHS = [
    "/v1/now",
    "/v1/benefits",
    "/v1/timeline",
    "/v1/documents",
    "/v1/scenarios",
    "/v1/drafts",
    "/v1/file",
    "/v1/study-aid",
    "/v1/catalog",
    "/v1/me",
]
DETAIL_PATHS = [
    "/v1/documents/{id}",
    "/v1/decisions/{id}",
    "/v1/provenance/fact/{id}",
    "/v1/drafts/{id}",
    "/v1/scenarios/{id}",
]

EMPTY = {
    "/v1/now": {
        "today": TODAY.isoformat(),
        "findings": [],
        "open_deadline_count": 0,
        "coming_up": [],
        "benefits": [],
        "expected_monthly_total": None,
        "drafts_needing_action": [],
        "reminders": [],
    },
    "/v1/benefits": {"benefits": []},
    "/v1/timeline": {"today": TODAY.isoformat(), "entries": [], "events": []},
    "/v1/documents": {"documents": [], "attention_dismissed_ids": []},
    "/v1/scenarios": {"scenarios": []},
    "/v1/drafts": {"drafts": []},
    "/v1/file": {"facts": []},
    # The year is the test clock's: not a student, so the card doesn't apply (ADR-0034). The
    # return date is the rule's 30 April of the year after it, not the clock's day.
    "/v1/study-aid": {
        "today": TODAY.isoformat(),
        "year": TODAY.year,
        "applies": False,
        "reason": "not_a_student",
        "return_by": f"{TODAY.year + 1}-04-30",
        "result": None,
    },
}

# Any recorded cassettes: the demo replays from a directory of them (ADR-0027).
CASSETTES = (
    Path(__file__).resolve().parents[3] / "evals" / "fixtures" / "llm" / "agents" / "explain"
)


@pytest.mark.parametrize("path", [*LIST_PATHS, *DETAIL_PATHS])
async def test_a_request_without_a_principal_is_401(
    app: FastAPI, client: httpx.AsyncClient, path: str
) -> None:
    app.dependency_overrides.pop(get_principal, None)
    response = await client.get(path.format(id=new_id()))
    assert response.status_code == 401
    assert response.json() == {"detail": "not_authenticated"}


@pytest.mark.parametrize("path", sorted(EMPTY))
async def test_an_empty_case_file(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    path: str,
) -> None:
    sign_in(await register(services))
    response = await client.get(path)
    assert response.status_code == 200
    assert response.json() == EMPTY[path]


@pytest.mark.parametrize("path", DETAIL_PATHS)
async def test_an_unknown_id_is_404(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    path: str,
) -> None:
    sign_in(await register(services))
    response = await client.get(path.format(id=new_id()))
    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


async def test_a_user_without_a_key_is_404(
    sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    # A deleted user has no key (ADR-0009); its views are gone.
    sign_in(new_id())
    response = await client.get("/v1/now")
    assert response.status_code == 404


async def test_another_users_data_never_appears(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_a, user_b = await register(services), await register(services)
    case_a = await seed_case(services, user_a, "TEST-marker-user-a")
    case_b = await seed_case(services, user_b, "TEST-marker-user-b")
    sign_in(user_a)

    bodies = [(await client.get(path)).text for path in LIST_PATHS]
    bodies.append((await client.get(f"/v1/documents/{case_a.document.id}")).text)
    bodies.append((await client.get(f"/v1/decisions/{case_a.decision.id}")).text)
    text = "\n".join(bodies)

    # The check would pass trivially if user A's own data didn't show.
    assert "TEST-marker-user-a" in text
    assert str(case_a.drafts[0].id) in text
    assert "TEST-marker-user-b" not in text
    # A benefit's trace is decrypted for its owner only: the marker is in a step's source title.
    benefits = (await client.get("/v1/benefits")).json()["benefits"]
    traced = [b["trace"] for b in benefits if b["trace"] is not None]
    titles = [rule["title"] for t in traced for s in t["steps"] for rule in s["rules"]]
    assert titles == ["TEST-marker-user-a"]
    for object_id in case_b.ids() | {user_b}:
        assert str(object_id) not in text

    for path, object_id in [
        ("/v1/documents/{id}", case_b.document.id),
        ("/v1/decisions/{id}", case_b.decision.id),
        ("/v1/drafts/{id}", case_b.drafts[0].id),
    ]:
        response = await client.get(path.format(id=object_id))
        assert response.status_code == 404
        assert response.json() == {"detail": "not_found"}


# --- Response schemas ----------------------------------------------------------------------


# Routes that return a file, not a view model (tests/queries/test_queries_document_file.py,
# tests/queries/test_queries_agents_contract.py).
FILE_PATHS = {"/v1/documents/{document_id}/file", "/v1/drafts/{draft_id}/export"}


def _view_operations(schema: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for path, item in schema["paths"].items():
        if path.startswith("/v1/") and "get" in item and path not in FILE_PATHS:
            yield path, item["get"]


def _reachable(schema: dict[str, Any], node: Any, seen: set[str]) -> None:
    """Component names reachable from `node`, collected into `seen`."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            name = ref.rsplit("/", 1)[-1]
            if name not in seen:
                seen.add(name)
                _reachable(schema, schema["components"]["schemas"][name], seen)
        for value in node.values():
            _reachable(schema, value, seen)
    elif isinstance(node, list):
        for value in node:
            _reachable(schema, value, seen)


# Keys that describe a schema without constraining it; a schema of only these accepts anything
# (Pydantic writes `x: Any` as `{"title": "X"}`).
_ANNOTATIONS = {"title", "description", "default", "examples"}


def _untyped(node: dict[str, Any], where: str) -> Iterator[str]:
    """Places in a schema that accept any JSON value: a schema of annotations only,
    `additionalProperties: true`, or an object with neither properties nor typed additional
    properties. Walks subschemas only, not values such as `default`."""
    if set(node) <= _ANNOTATIONS or node.get("additionalProperties") is True:
        yield where
    if node.get("type") == "object" and not (
        "properties" in node or isinstance(node.get("additionalProperties"), dict)
    ):
        yield where
    for name, subschema in node.get("properties", {}).items():
        yield from _untyped(subschema, f"{where}.{name}")
    for key in ("items", "additionalProperties"):
        if isinstance(node.get(key), dict):
            yield from _untyped(node[key], f"{where}.{key}")
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for index, subschema in enumerate(node.get(key, [])):
            yield from _untyped(subschema, f"{where}.{key}[{index}]")


class _Loose(BaseModel):
    a: Any
    b: object
    c: dict[str, Any]
    d: list[Any]
    e: Any | None
    f: dict  # type: ignore[type-arg]


class _Strict(BaseModel):
    a: dict[str, str]
    b: list[int] | None
    c: tuple[int, str]


def test_the_untyped_check_finds_every_way_to_accept_anything() -> None:
    loose = list(_untyped(_Loose.model_json_schema(), "_Loose"))
    assert {place.split(".")[1] for place in loose} == set("abcdef")
    assert list(_untyped(_Strict.model_json_schema(), "_Strict")) == []


def _view_components(app: FastAPI) -> tuple[dict[str, Any], set[str]]:
    schema = app.openapi()
    names: set[str] = set()
    for _, operation in _view_operations(schema):
        _reachable(schema, operation["responses"]["200"], names)
    return schema, names


def test_every_view_route_has_a_typed_response_model(app: FastAPI) -> None:
    schema = app.openapi()
    paths = {path for path, _ in _view_operations(schema)}
    assert paths == {
        *LIST_PATHS,
        "/v1/documents/{document_id}",
        "/v1/decisions/{decision_id}",
        "/v1/provenance/{object_type}/{object_id}",
        "/v1/drafts/{draft_id}",
        "/v1/scenarios/{scenario_id}",
        # The agents' contract (task 7.1); answered 501 until their tasks land.
        "/v1/decisions/{decision_id}/explanation",
        "/v1/chat/threads",
        "/v1/chat/threads/{thread_id}",
        # Public corpus data, not a case-file view, but typed the same way (task 5.10).
        "/v1/corpus/section-versions/{section_version_id}",
        # The word diff and the versions of a section (task 13.2), the amount's lineage (13.3).
        "/v1/corpus/section-versions/{section_version_id}/diff",
        "/v1/corpus/section-versions/{section_version_id}/versions",
        "/v1/benefits/{benefit_id}/lineage",
    }
    for path, operation in _view_operations(schema):
        body = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert set(body) == {"$ref"}, path


def test_no_view_schema_accepts_untyped_values(app: FastAPI) -> None:
    schema, names = _view_components(app)
    assert {"NowView", "FindingItem", "DraftItem", "FactItem", "CatalogView"} <= names
    problems = [
        place
        for name in sorted(names)
        for place in _untyped(schema["components"]["schemas"][name], name)
    ]
    assert problems == []


def test_every_field_of_a_view_schema_is_required(app: FastAPI) -> None:
    # Clients can rely on every field being present, also the discriminator `kind`.
    schema, names = _view_components(app)
    for name in names:
        component = schema["components"]["schemas"][name]
        if "properties" in component:
            assert set(component.get("required", [])) == set(component["properties"]), name


def test_every_offered_action_is_a_routable_user_command() -> None:
    routable = {spec.name for spec in registry if spec.http_routable}
    assert {action.value for action in UserAction} <= routable


async def test_the_demo_clock_sets_today(
    services: CommandServices,
    migrated_database: str,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    app: FastAPI,
) -> None:
    # The app's own services come from its lifespan; S3 is only configured, never reached.
    demo = create_app(
        Settings(
            database_url=migrated_database,  # type: ignore[arg-type]
            master_key=base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
            oidc_issuer="http://issuer.test/realms/raindeer",
            s3_endpoint="http://s3.test",
            s3_access_key="TEST",  # type: ignore[arg-type]
            s3_secret_key="TEST",  # type: ignore[arg-type]
            synthetic_data_only=True,
            fixed_now="2026-10-05T09:00+03:00",  # type: ignore[arg-type]
            # The chat's model client (task 7.13): configured, never called.
            llm_base_url="http://gateway.test",
            llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
            llm_replay_mode="replay",
            llm_cassettes=CASSETTES,
        )
    )
    async with demo.router.lifespan_context(demo):
        clock = demo.state.command_services.clock
    # The request runs on the test's rolled-back connection, with the demo app's clock.
    app.dependency_overrides[get_command_services] = lambda: dataclasses.replace(
        services, clock=clock
    )
    sign_in(await register(services))

    response = await client.get("/v1/now")

    assert response.status_code == 200
    assert response.json()["today"] == "2026-10-05"
