"""POST /v1/commands/<name>: one typed route per user command, errors mapped as in ADR-0008.

The principal is a test override (token validation: test_commands_auth.py); command services
share the test connection.
"""

import base64
from collections.abc import AsyncIterator
from datetime import date
from uuid import UUID

import httpx
import pytest
from command_support import (
    SENTINEL,
    read_drafts,
    read_events,
    read_facts,
    read_obligations,
    register,
    seed_deadline,
    seed_draft,
    seed_fact,
    seed_finding,
    seed_proposal,
    seed_source,
)
from fastapi import FastAPI

from raindeer.api.app import create_app
from raindeer.api.commands import ERROR_STATUS, OWN_ROUTE_COMMANDS, error_status
from raindeer.api.deps import Principal, get_command_services, get_principal
from raindeer.commands import registry
from raindeer.commands._framework import (
    ActorNotPermittedError,
    CommandError,
    CommandServices,
    IdempotencyConflictError,
    InvalidInputError,
    ObjectNotFoundError,
    ProposalOutdatedError,
    TransitionNotAllowedError,
    UnknownCommandError,
)
from raindeer.config import Settings
from raindeer.domain.findings import PossibleEntitlementPayload
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import DeadlineStatus, DraftStatus, FactStatus
from raindeer.domain.values import DateValue

TEST_MASTER_KEY = base64.b64encode(bytes(32)).decode()
# An amount that would stand out in a response or a log.
SENTINEL_NUMBER = 7_391_137


@pytest.fixture
def app(services: CommandServices, migrated_database: str) -> FastAPI:
    settings = Settings(
        database_url=migrated_database,
        master_key=TEST_MASTER_KEY,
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


def _sign_in(app: FastAPI, user_id: UUID) -> None:
    app.dependency_overrides[get_principal] = lambda: Principal(user_id=user_id)


async def _post(
    client: httpx.AsyncClient, name: str, body: object, key: UUID | str | None = None
) -> httpx.Response:
    headers = {} if key is None else {"Idempotency-Key": str(key)}
    return await client.post(f"/v1/commands/{name}", json=body, headers=headers)


async def test_update_preferences(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)

    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())

    assert response.status_code == 200
    body = response.json()
    (event,) = [e for e in await read_events(services, user_id) if e.command != "register_user"]
    assert body == {
        "event_id": str(event.id),
        "replayed": False,
        "objects": [{"type": "user", "id": str(user_id), "status": "active"}],
    }
    assert (event.actor_kind, event.actor_id) == ("user", str(user_id))


async def test_replay_and_conflict(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    key = new_id()

    first = await _post(client, "update_preferences", {"locale": "en"}, key)
    again = await _post(client, "update_preferences", {"locale": "en"}, key)
    other = await _post(client, "update_preferences", {"locale": "sv"}, key)

    assert again.status_code == 200
    assert again.json() == {**first.json(), "replayed": True}
    assert other.status_code == 409
    assert other.json() == {"detail": "idempotency_conflict"}
    assert len(await read_events(services, user_id)) == 2


async def test_idempotency_key_is_required(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    _sign_in(app, await register(services))
    missing = await _post(client, "update_preferences", {"locale": "en"})
    malformed = await _post(client, "update_preferences", {"locale": "en"}, "not-a-uuid")
    assert missing.status_code == 422
    assert malformed.status_code == 422
    assert "not-a-uuid" not in malformed.text


async def test_invalid_body_is_422_without_input_values(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    _sign_in(app, await register(services))
    response = await _post(
        client, "update_preferences", {"locale": SENTINEL, "note": SENTINEL}, new_id()
    )
    assert response.status_code == 422
    assert SENTINEL not in response.text
    locations = {tuple(error["loc"]) for error in response.json()["detail"]}
    assert locations == {("body", "locale"), ("body", "note")}


@pytest.mark.parametrize("name", ["register_user", "no_such_command"])
async def test_system_only_and_unknown_commands_are_not_routes(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, name: str
) -> None:
    _sign_in(app, await register(services))
    response = await _post(client, name, {"keycloak_sub": "TEST-x"}, new_id())
    assert response.status_code == 404


async def test_unknown_user_is_404(app: FastAPI, client: httpx.AsyncClient) -> None:
    _sign_in(app, new_id())
    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())
    assert response.status_code == 404
    assert response.json() == {"detail": "not_found"}


async def test_without_a_principal_the_request_is_401(client: httpx.AsyncClient) -> None:
    response = await _post(client, "update_preferences", {"locale": "en"}, new_id())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_openapi_has_a_typed_route_per_user_command(app: FastAPI) -> None:
    schema = app.openapi()
    command_paths = {path for path in schema["paths"] if path.startswith("/v1/commands/")}
    assert command_paths == {
        f"/v1/commands/{spec.name}"
        for spec in registry
        if spec.http_routable and spec.name not in OWN_ROUTE_COMMANDS
    }
    assert "/v1/commands/update_preferences" in command_paths
    operation = schema["paths"]["/v1/commands/update_preferences"]["post"]
    assert operation["operationId"] == "update_preferences"
    body_schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert body_schema == {"$ref": "#/components/schemas/UpdatePreferences"}
    assert {"locale", "plain_language", "email_reminders"} <= set(
        schema["components"]["schemas"]["UpdatePreferences"]["properties"]
    )
    response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert response_schema == {"$ref": "#/components/schemas/CommandResult"}
    header = next(p for p in operation["parameters"] if p["in"] == "header")
    assert (header["name"], header["required"]) == ("idempotency-key", True)


def test_openapi_types_fact_values(app: FastAPI) -> None:
    schemas = app.openapi()["components"]["schemas"]
    value = schemas["OnboardingAnswer"]["properties"]["value"]
    assert value == schemas["CorrectFact"]["properties"]["value"]
    assert value["discriminator"]["propertyName"] == "type"
    assert set(value["discriminator"]["mapping"]) == {
        "money",
        "integer",
        "boolean",
        "date",
        "period",
        "code",
    }


async def test_answer_onboarding(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    answers = [
        {"key": "housing.rent_monthly", "value": {"type": "money", "value": {"cents": 78_000}}},
        {"key": "situation.since", "value": {"type": "date", "value": "2026-04-01"}},
        {"key": "benefits.receives_yleistuki", "value": {"type": "boolean", "value": True}},
    ]

    response = await _post(client, "answer_onboarding", {"answers": answers}, new_id())

    assert response.status_code == 200
    facts = await read_facts(services, user_id)
    assert response.json()["objects"] == [
        {"type": "fact", "id": str(fact.id), "status": "confirmed"} for fact in facts
    ]
    assert [fact.key for fact in facts] == [answer["key"] for answer in answers]
    assert facts[1].value == DateValue(value=date(2026, 4, 1))


@pytest.mark.parametrize(
    "value",
    [
        {"type": "integer", "value": SENTINEL_NUMBER},
        {"type": "code", "value": "test_sentinel_c4m8"},
    ],
)
async def test_answer_of_the_wrong_type_is_422_without_the_value(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, value: dict[str, object]
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    answers = [{"key": "housing.rent_monthly", "value": value}]

    response = await _post(client, "answer_onboarding", {"answers": answers}, new_id())

    assert response.status_code == 422
    assert response.json() == {"detail": [{"loc": ["body", "answers", 0], "type": "value_error"}]}
    assert str(SENTINEL_NUMBER) not in response.text
    assert "sentinel" not in response.text
    assert await read_facts(services, user_id) == []


async def test_correction_of_the_wrong_type_is_422(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    fact = await seed_fact(services, user_id, FactStatus.CONFIRMED)
    body = {"fact_id": str(fact.id), "value": {"type": "integer", "value": SENTINEL_NUMBER}}

    response = await _post(client, "correct_fact", body, new_id())

    assert response.status_code == 422
    # The same shape as a 422 from the body's own validation.
    assert response.json() == {"detail": [{"loc": ["body", "value"], "type": "value_error"}]}
    assert str(SENTINEL_NUMBER) not in response.text
    assert await read_facts(services, user_id) == [fact]


async def test_fact_errors_over_http(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    dismissed = await seed_fact(services, user_id, FactStatus.DISMISSED)
    foreign = await seed_fact(services, await register(services))

    conflict = await _post(client, "confirm_fact", {"fact_id": str(dismissed.id)}, new_id())
    not_found = await _post(client, "confirm_fact", {"fact_id": str(foreign.id)}, new_id())

    assert (conflict.status_code, conflict.json()) == (409, {"detail": "invalid_transition"})
    assert (not_found.status_code, not_found.json()) == (404, {"detail": "not_found"})


@pytest.mark.parametrize("status", [DeadlineStatus.PROPOSED, DeadlineStatus.DISMISSED])
async def test_completing_a_deadline_that_is_not_tracked_is_409(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, status: DeadlineStatus
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    deadline = await seed_deadline(services, user_id, status)

    response = await _post(client, "complete_deadline", {"deadline_id": str(deadline.id)}, new_id())

    assert (response.status_code, response.json()) == (409, {"detail": "invalid_transition"})
    assert len(await read_events(services, user_id)) == 1


@pytest.mark.parametrize("command", ["accept_finding", "dismiss_finding"])
async def test_another_users_finding_is_404(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices, command: str
) -> None:
    _sign_in(app, await register(services))
    payload = PossibleEntitlementPayload(
        benefit_code=BenefitCode.TOIMEENTULOTUKI, rules_version="rules-v0"
    )
    foreign = await seed_finding(services, await register(services), payload)

    response = await _post(client, command, {"finding_id": str(foreign.id)}, new_id())

    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_accepting_a_proposal_returns_what_its_command_changed(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    fact = await seed_fact(services, user_id)
    proposal = await seed_proposal(services, user_id, fact.id)

    response = await _post(client, "accept_finding", {"finding_id": str(proposal.id)}, new_id())

    assert response.status_code == 200
    accepted, followed_up = (await read_events(services, user_id))[1:]
    assert response.json() == {
        "event_id": str(accepted.id),
        "replayed": False,
        "objects": [
            {"type": "finding", "id": str(proposal.id), "status": "accepted"},
            {"type": "fact", "id": str(fact.id), "status": "confirmed"},
        ],
    }
    assert (accepted.command, followed_up.command) == ("accept_finding", "confirm_fact")
    assert accepted.correlation_id == followed_up.correlation_id


async def test_accepting_an_outdated_proposal_is_one_409(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    # The fact was resolved without closing the proposal: its follow-up no longer fits.
    fact = await seed_fact(services, user_id, FactStatus.DISMISSED)
    proposal = await seed_proposal(services, user_id, fact.id)

    response = await _post(client, "accept_finding", {"finding_id": str(proposal.id)}, new_id())

    assert (response.status_code, response.json()) == (409, {"detail": "proposal_outdated"})
    assert len(await read_events(services, user_id)) == 1


def test_openapi_types_draft_inputs(app: FastAPI) -> None:
    schemas = app.openapi()["components"]["schemas"]
    create, advance = (
        schemas["CreateDraft"]["properties"],
        schemas["AdvanceDraftStatus"]["properties"],
    )
    # Optional: without a type, the source decision's appeal route picks it (task 7.10).
    assert create["type"]["anyOf"] == [{"$ref": "#/components/schemas/DraftType"}, {"type": "null"}]
    assert create["language"]["anyOf"] == [
        {"$ref": "#/components/schemas/Locale"},
        {"type": "null"},
    ]
    assert advance["status"] == {"$ref": "#/components/schemas/DraftStatus"}
    # The object types a draft can start from are part of the contract.
    assert schemas["DraftSource"]["properties"]["type"]["enum"] == [
        "document",
        "decision",
        "benefit",
        "fact",
        "deadline",
        "obligation",
        "finding",
        "scenario",
    ]
    fields = schemas["UpdateDraftFields"]["properties"]["fields"]
    assert (fields["type"], fields["minProperties"], fields["maxProperties"]) == ("object", 1, 50)


async def test_a_draft_over_http(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    source = await seed_source(services, user_id, ObjectType.DECISION)
    body = {
        "type": "change_report",
        "source_object": {"type": "decision", "id": str(source.id)},
    }

    created = await _post(client, "create_draft", body, new_id())
    draft_id = created.json()["objects"][0]["id"]
    edit = {"draft_id": draft_id, "fields": {"change_description": SENTINEL}}
    edited = await _post(client, "update_draft_fields", edit, new_id())
    step = {"draft_id": draft_id, "status": "ready"}
    advanced = await _post(client, "advance_draft_status", step, new_id())

    responses = [created, edited, advanced]
    assert [response.status_code for response in responses] == [200, 200, 200]
    assert [response.json()["objects"] for response in responses] == [
        [{"type": "draft", "id": draft_id, "status": status}]
        for status in ("drafting", "drafting", "ready")
    ]
    # A result names the draft; what was filled in is read back through the views.
    assert SENTINEL not in edited.text
    (draft,) = await read_drafts(services, user_id)
    assert (draft.status, draft.fields) == (DraftStatus.READY, {"change_description": SENTINEL})
    assert draft.source_object == source
    assert len(await read_events(services, user_id)) == 4


async def test_draft_errors_over_http(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    draft = await seed_draft(services, user_id)
    foreign = await seed_source(services, await register(services), ObjectType.DECISION)
    skip = {"draft_id": str(draft.id), "status": "submitted"}
    from_foreign = {
        "type": "reconsideration_request",
        "source_object": {"type": "decision", "id": str(foreign.id)},
    }

    skipped = await _post(client, "advance_draft_status", skip, new_id())
    not_found = await _post(client, "create_draft", from_foreign, new_id())

    assert (skipped.status_code, skipped.json()) == (409, {"detail": "invalid_transition"})
    assert (not_found.status_code, not_found.json()) == (404, {"detail": "not_found"})
    assert await read_drafts(services, user_id) == [draft]
    assert len(await read_events(services, user_id)) == 1


async def test_fields_outside_the_spec_are_422_with_location_and_type(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    draft = await seed_draft(services, user_id)
    fields = {"reason": SENTINEL, "reply_format": SENTINEL.lower(), "own_words": "x" * 4001}
    body = {"draft_id": str(draft.id), "fields": fields}

    response = await _post(client, "update_draft_fields", body, new_id())

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {"loc": ["body", "fields"], "type": "unknown_field"},
            {"loc": ["body", "fields", "reply_format"], "type": "unknown_code"},
            {"loc": ["body", "fields", "own_words"], "type": "too_long"},
        ]
    }
    assert SENTINEL not in response.text and SENTINEL.lower() not in response.text
    assert await read_drafts(services, user_id) == [draft]


async def test_a_source_the_spec_doesnt_take_is_422(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    # A housing allowance decision with no appeal instructions: not one to appeal.
    source = await seed_source(services, user_id, ObjectType.DECISION)
    body = {"type": "appeal", "source_object": {"type": "decision", "id": str(source.id)}}

    response = await _post(client, "create_draft", body, new_id())

    assert (response.status_code, response.json()) == (
        422,
        {"detail": [{"loc": ["body", "source_object"], "type": "wrong_appeal_route"}]},
    )
    assert await read_drafts(services, user_id) == []


async def test_refused_draft_fields_are_422_without_names_or_texts(
    app: FastAPI, client: httpx.AsyncClient, services: CommandServices
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    draft = await seed_draft(services, user_id)
    body = {"draft_id": str(draft.id), "fields": {SENTINEL: SENTINEL, "reason": [SENTINEL]}}

    response = await _post(client, "update_draft_fields", body, new_id())

    assert response.status_code == 422
    assert response.json() == {"detail": [{"loc": ["body", "fields"], "type": "value_error"}]}
    assert SENTINEL not in response.text
    assert await read_drafts(services, user_id) == [draft]


@pytest.mark.parametrize(
    ("change", "location", "type"),
    [
        ({"recurrence": f"FREQ=DAILY;X-{SENTINEL}=1"}, "recurrence", "value_error"),
        ({"first_due": "2026-10-20"}, "first_due", "not_an_occurrence"),
        # Checked by the handler against today, with the same shape.
        ({"first_due": "2026-09-15"}, "first_due", "in_the_past"),
    ],
)
async def test_a_refused_obligation_is_422_with_location_and_type_only(
    app: FastAPI,
    client: httpx.AsyncClient,
    services: CommandServices,
    change: dict[str, str],
    location: str,
    type: str,
) -> None:
    user_id = await register(services)
    _sign_in(app, user_id)
    body = {
        "kind": "income_reporting",
        "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
        "first_due": "2026-10-15",
        **change,
    }

    response = await _post(client, "add_obligation", body, new_id())

    assert response.status_code == 422
    assert response.json() == {"detail": [{"loc": ["body", location], "type": type}]}
    assert SENTINEL not in response.text
    assert await read_obligations(services, user_id) == []


def _all_subclasses(cls: type) -> set[type]:
    return {sub for direct in cls.__subclasses__() for sub in {direct, *_all_subclasses(direct)}}


def test_every_command_error_has_an_http_status() -> None:
    assert _all_subclasses(CommandError) <= set(ERROR_STATUS)


# ADR-0008, "Errors".
@pytest.mark.parametrize(
    ("error", "status"),
    [
        (UnknownCommandError("x"), 404),
        (InvalidInputError("x", []), 422),
        (ActorNotPermittedError("x"), 403),
        (ObjectNotFoundError("x"), 404),
        (TransitionNotAllowedError("x"), 409),
        (IdempotencyConflictError("x"), 409),
        (ProposalOutdatedError("x"), 409),
    ],
)
def test_error_statuses_follow_the_adr(error: CommandError, status: int) -> None:
    assert error_status(error) == status


def test_a_subclass_gets_its_parents_status() -> None:
    class StaleObjectError(ObjectNotFoundError):
        pass

    assert error_status(StaleObjectError("x")) == 404
