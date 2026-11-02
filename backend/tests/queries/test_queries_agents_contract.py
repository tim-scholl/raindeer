"""The agents' API contract (task 7.1, ADR-0023): every route and command is in the schema with
typed bodies, and those whose task hasn't landed answer 501 `not_implemented` over HTTP."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from query_support import register

from raindeer.api.deps import get_principal
from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id

GET_ROUTES = [
    "/v1/decisions/{id}/explanation?locale=fi",
    "/v1/chat/threads",
    "/v1/chat/threads?context_type=decision&context_id={id}",
    "/v1/chat/threads/{id}",
    "/v1/drafts/{id}/export?format=docx",
    "/v1/drafts/{id}/export?format=pdf",
]
CHAT_BODY = {"message": "TEST question", "locale": "fi"}
COMMAND_BODIES: dict[str, Callable[[UUID], dict[str, Any]]] = {
    "request_explanation": lambda id: {"decision_id": str(id), "locale": "sv"},
    "generate_draft_text": lambda id: {"draft_id": str(id)},
    "discard_draft": lambda id: {"draft_id": str(id)},
}
NOT_IMPLEMENTED = {"detail": "not_implemented"}


@pytest.fixture
async def signed_in(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    user_id = await register(services)
    sign_in(user_id)
    return user_id


@pytest.mark.parametrize("path", GET_ROUTES)
async def test_a_route_without_its_task_is_501(
    signed_in: UUID, client: httpx.AsyncClient, path: str
) -> None:
    response = await client.get(path.format(id=new_id()))
    assert response.status_code == 501
    assert response.json() == NOT_IMPLEMENTED


async def test_chat_is_501_before_any_stream(signed_in: UUID, client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/chat", json=CHAT_BODY, headers={"Idempotency-Key": str(new_id())}
    )
    assert response.status_code == 501
    assert response.headers["content-type"] == "application/json"
    assert response.json() == NOT_IMPLEMENTED


@pytest.mark.parametrize("name", sorted(COMMAND_BODIES))
async def test_a_command_without_its_task_is_501(
    signed_in: UUID, client: httpx.AsyncClient, name: str
) -> None:
    response = await client.post(
        f"/v1/commands/{name}",
        json=COMMAND_BODIES[name](new_id()),
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 501
    assert response.json() == NOT_IMPLEMENTED


async def test_post_chat_message_runs_only_from_the_chat_route(
    signed_in: UUID, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        "/v1/commands/post_chat_message",
        json=CHAT_BODY,
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    ("path", "body", "problem"),
    [
        ("/v1/decisions/{id}/explanation?locale=de", None, "enum"),
        ("/v1/decisions/{id}/explanation", None, "missing"),
        ("/v1/drafts/{id}/export?format=odt", None, "enum"),
        ("/v1/chat/threads?context_type=user&context_id={id}", None, "literal_error"),
        ("/v1/chat", {"message": "   ", "locale": "fi"}, "string_too_short"),
        (
            "/v1/chat",
            {"message": "TEST", "locale": "fi", "context": {"type": "user", "id": "x"}},
            "literal_error",
        ),
    ],
)
async def test_invalid_input_is_422_before_the_501(
    signed_in: UUID, client: httpx.AsyncClient, path: str, body: Any, problem: str
) -> None:
    url = path.format(id=new_id())
    if body is None:
        response = await client.get(url)
    else:
        response = await client.post(url, json=body, headers={"Idempotency-Key": str(new_id())})
    assert response.status_code == 422
    assert problem in {error["type"] for error in response.json()["detail"]}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v1/decisions/{id}/explanation?locale=fi"),
        ("GET", "/v1/chat/threads"),
        ("GET", "/v1/chat/threads/{id}"),
        ("GET", "/v1/drafts/{id}/export?format=pdf"),
        ("POST", "/v1/chat"),
    ],
)
async def test_without_a_principal_it_is_401(
    app: FastAPI, client: httpx.AsyncClient, method: str, path: str
) -> None:
    app.dependency_overrides.pop(get_principal, None)
    response = await client.request(
        method, path.format(id=new_id()), json=CHAT_BODY if method == "POST" else None
    )
    assert response.status_code == 401


# --- The schema ----------------------------------------------------------------------------


def _ref(node: dict[str, Any]) -> str:
    return str(node["$ref"]).rsplit("/", 1)[-1]


def test_the_contract_is_in_the_schema_with_typed_bodies(app: FastAPI) -> None:
    schema = app.openapi()
    paths = schema["paths"]
    json_body = ("content", "application/json", "schema")

    def body_of(operation: dict[str, Any]) -> str:
        node = operation["requestBody"]
        for key in json_body:
            node = node[key]
        return _ref(node)

    def ok_of(operation: dict[str, Any], media: str = "application/json") -> str:
        return _ref(operation["responses"]["200"]["content"][media]["schema"])

    assert body_of(paths["/v1/chat"]["post"]) == "PostChatMessage"
    assert ok_of(paths["/v1/chat"]["post"], "text/event-stream") == "ChatStreamEvent"
    assert ok_of(paths["/v1/chat/threads"]["get"]) == "ChatThreadsView"
    assert ok_of(paths["/v1/chat/threads/{thread_id}"]["get"]) == "ChatThreadDetail"
    assert ok_of(paths["/v1/decisions/{decision_id}/explanation"]["get"]) == "ExplanationView"
    assert ok_of(paths["/v1/drafts/{draft_id}"]["get"]) == "DraftDetail"
    export = paths["/v1/drafts/{draft_id}/export"]["get"]["responses"]["200"]["content"]
    assert set(export) == {
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    for name, model in [
        ("request_explanation", "RequestExplanation"),
        ("generate_draft_text", "GenerateDraftText"),
        ("discard_draft", "DiscardDraft"),
    ]:
        assert body_of(paths[f"/v1/commands/{name}"]["post"]) == model
    assert "/v1/commands/post_chat_message" not in paths
    stub_paths = [
        ("/v1/chat", "post"),
        ("/v1/chat/threads", "get"),
        ("/v1/chat/threads/{thread_id}", "get"),
        ("/v1/decisions/{decision_id}/explanation", "get"),
        ("/v1/drafts/{draft_id}/export", "get"),
    ]
    for path, method in stub_paths:
        assert "501" in paths[path][method]["responses"], path
    assert "501" not in paths["/v1/drafts/{draft_id}"]["get"]["responses"]
