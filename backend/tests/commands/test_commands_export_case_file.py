"""export_case_file: the event records the export; the bundle is only in the HTTP response.

Every case table is covered by tests/db/test_db_user_tables.py; these tests check the command,
the route and what the bundle leaves out.
"""

import base64
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from command_support import (
    NOW,
    SENTINEL,
    read_events,
    read_user,
    register,
    seed_deadline,
    seed_fact,
)
from fastapi import FastAPI
from test_commands_chat import what_if_answer

from raindeer.api.app import create_app
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandServices,
    InvalidInputError,
    dispatch,
)
from raindeer.commands.record_chat_answer import CHAT_AGENT
from raindeer.config import Settings
from raindeer.domain.actors import ActorKind
from raindeer.domain.chat import ChatAnswerContent
from raindeer.domain.ids import new_id
from raindeer.domain.models import ChatMessage
from raindeer.domain.statuses import FactStatus
from raindeer.storage import StorageUnavailableError
from raindeer.storage.memory import InMemoryDocumentStore

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def app(services: CommandServices, migrated_database: str) -> FastAPI:
    settings = Settings(
        database_url=migrated_database,
        master_key=base64.b64encode(bytes(32)).decode(),
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    app = create_app(settings)
    app.dependency_overrides[get_command_services] = lambda: services
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def _signed_in(services: CommandServices, app: FastAPI) -> UUID:
    user_id = await register(services)
    app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)
    return user_id


async def _export(client: httpx.AsyncClient, key: UUID | None = None) -> httpx.Response:
    headers = {"Idempotency-Key": str(key or new_id())}
    return await client.post("/v1/commands/export_case_file", json={}, headers=headers)


async def test_bundle_holds_the_decrypted_case_file(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    fact = await seed_fact(services, user_id, FactStatus.CONFIRMED)
    deadline = await seed_deadline(services, user_id)

    response = await _export(client)

    assert response.status_code == 200
    body = response.json()
    assert body["replayed"] is False
    bundle = body["bundle"]
    assert bundle["schema_version"] == "8"
    assert bundle["exported_at"] == NOW.isoformat().replace("+00:00", "Z")
    assert bundle["user"] == {
        "id": str(user_id),
        "locale": "fi",
        "plain_language": False,
        "email_reminders": True,
        "status": "active",
        "created_at": "2026-09-29T10:00:00Z",
        "updated_at": "2026-09-29T10:00:00Z",
    }
    (exported_fact,) = bundle["objects"]["facts"]
    assert exported_fact["id"] == str(fact.id)
    assert exported_fact["value"] == {
        "type": "money",
        "value": {"cents": 78_000, "currency": "EUR"},
    }
    (exported_deadline,) = bundle["objects"]["deadlines"]
    assert exported_deadline["rule_inputs"]["note"] == SENTINEL
    assert exported_deadline["id"] == str(deadline.id)
    assert bundle["objects"]["drafts"] == []
    assert bundle["files"] == []
    # Read after the command committed, so the export's own event is in it.
    events = [event["command"] for event in bundle["events"]]
    assert events == ["register_user", "export_case_file"]
    assert bundle["events"][-1]["id"] == body["event_id"]


async def test_bundle_holds_a_what_if_answer_with_its_simulations_and_estimates(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    turn = new_id()
    asked = await dispatch(
        services,
        "post_chat_message",
        {"message": "TEST Alivuokralainen maksaisi 300 euroa", "locale": "fi", "agent": "what_if"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=turn,
    )
    (question_ref,) = asked.objects
    answer = what_if_answer(question_ref.id)
    await dispatch(
        services,
        "record_chat_answer",
        {
            "message_id": str(new_id()),
            "question_id": str(question_ref.id),
            "outcome": answer.model_dump(mode="json"),
            "verifier_alias": "raindeer-verify",
        },
        actor=Actor.system(CHAT_AGENT),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=turn,
    )

    bundle = (await _export(client)).json()["bundle"]

    question, exported = (ChatMessage.model_validate(m) for m in bundle["objects"]["chat_messages"])
    assert (question.agent.value, exported.agent.value) == ("what_if", "what_if")
    assert isinstance(exported.content, ChatAnswerContent)
    assert exported.content == answer
    (estimate,) = bundle["objects"]["chat_messages"][1]["content"]["estimates"]
    # Exact quantities, as decimal strings; the amount in cents.
    assert estimate["inputs"][0]["value"] == "780"
    assert estimate["amount"] == {"cents": 48_000, "currency": "EUR"}
    # An estimate is in the message alone: no fact, benefit, deadline or scenario.
    for table in ("facts", "benefits", "deadlines", "scenarios", "findings"):
        assert bundle["objects"][table] == []


async def test_bundle_leaves_out_keys_hashes_and_the_subject(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    user = await read_user(services, user_id)
    assert user is not None and user.keycloak_sub is not None

    response = await _export(client)

    events = response.json()["bundle"]["events"]
    fields = {"id", "command", "actor_kind", "actor_id", "correlation_id", "result", "created_at"}
    assert [set(event) for event in events] == [fields, fields]
    assert user.keycloak_sub not in response.text
    for word in ("wrapped", "payload_hash", "idempotency_key", "keycloak_sub"):
        assert word not in response.text


async def test_event_records_the_export_without_values(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    await seed_fact(services, user_id)

    response = await _export(client)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", "export_case_file"]
    assert str(events[-1].id) == response.json()["event_id"]
    assert (events[-1].actor_kind, events[-1].actor_id) == (ActorKind.USER, str(user_id))
    assert events[-1].result == ()


async def test_replay_writes_no_event_and_returns_a_current_bundle(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    key = new_id()
    first = (await _export(client, key)).json()
    fact = await seed_fact(services, user_id)

    again = (await _export(client, key)).json()

    assert again["event_id"] == first["event_id"]
    assert (first["replayed"], again["replayed"]) == (False, True)
    assert [f["id"] for f in again["bundle"]["objects"]["facts"]] == [str(fact.id)]
    assert len(await read_events(services, user_id)) == 2


async def test_input_takes_no_fields(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    headers = {"Idempotency-Key": str(new_id())}
    response = await client.post(
        "/v1/commands/export_case_file", json={"tables": ["facts"]}, headers=headers
    )
    assert response.status_code == 422


async def test_needs_an_idempotency_key(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    response = await client.post("/v1/commands/export_case_file", json={})
    assert response.status_code == 422


async def test_a_deleted_user_gets_404(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    response = await _export(client)
    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


def test_route_has_a_typed_response(app: FastAPI) -> None:
    operation = app.openapi()["paths"]["/v1/commands/export_case_file"]["post"]
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/ExportResult"}


@pytest.mark.parametrize("actor", [Actor.agent("test_agent"), Actor.system("test_job")])
async def test_only_the_user_exports(services: CommandServices, actor: Actor) -> None:
    user_id = await register(services)
    with pytest.raises(ActorNotPermittedError):
        await dispatch(
            services,
            "export_case_file",
            {},
            actor=actor,
            user_id=user_id,
            idempotency_key=new_id(),
        )
    assert len(await read_events(services, user_id)) == 1


async def test_dispatch_refuses_unknown_fields(services: CommandServices) -> None:
    user_id = await register(services)
    input: dict[str, Any] = {"everything": True}
    with pytest.raises(InvalidInputError):
        await dispatch(
            services,
            "export_case_file",
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )


def _store(services: CommandServices) -> InMemoryDocumentStore:
    assert isinstance(services.document_store, InMemoryDocumentStore)
    return services.document_store


async def _upload(client: httpx.AsyncClient, data: bytes) -> UUID:
    files = {"file": ("TEST.png", data, "image/png")}
    response = await client.post("/v1/uploads", files=files)
    assert response.status_code == 200
    (ref,) = response.json()["objects"]
    return UUID(ref["id"])


async def test_bundle_holds_each_original_file(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _signed_in(services, app)
    first = PNG + SENTINEL.encode()
    second = PNG + b"TEST second file"
    first_id = await _upload(client, first)
    second_id = await _upload(client, second)

    bundle = (await _export(client)).json()["bundle"]

    assert [d["id"] for d in bundle["objects"]["documents"]] == [str(first_id), str(second_id)]
    assert [
        (f["document_id"], f["mime"], base64.b64decode(f["data"])) for f in bundle["files"]
    ] == [(str(first_id), "image/png", first), (str(second_id), "image/png", second)]


async def test_a_missing_object_is_exported_as_null(
    services: CommandServices, app: FastAPI, client: httpx.AsyncClient
) -> None:
    user_id = await _signed_in(services, app)
    document_id = await _upload(client, PNG + b"TEST")
    await _store(services).delete(user_id, document_id)

    bundle = (await _export(client)).json()["bundle"]

    assert bundle["files"] == [{"document_id": str(document_id), "mime": "image/png", "data": None}]


async def test_an_unavailable_store_is_503(
    services: CommandServices,
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _signed_in(services, app)
    await _upload(client, PNG + b"TEST")

    async def unavailable(*args: object) -> bytes:
        raise StorageUnavailableError("TEST")

    monkeypatch.setattr(_store(services), "get", unavailable)

    response = await _export(client)

    assert (response.status_code, response.json()) == (503, {"detail": "storage_unavailable"})
