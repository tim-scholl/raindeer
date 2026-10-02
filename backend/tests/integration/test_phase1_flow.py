"""Phase 1 end to end over HTTP: onboarding to account deletion, one event per step.

A user signs in with a signed token, answers onboarding, confirms the fact an agent proposed,
corrects one, writes a draft through to `answered`, exports the case file and deletes the account.
Agents have no HTTP route in phase 1, so the agent's call is dispatched in-process, as the agent
runtime will (phase 2 on). The values carry sentinels that a raw dump must never show.
"""

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from integration_support import Api
from sqlalchemy import text

from raindeer.commands._framework import Actor, dispatch
from raindeer.db.models import Base
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.security.crypto import DecryptionError, FieldCipher
from raindeer.security.keys import DataKey

USER, AGENT, SYSTEM = ActorKind.USER, ActorKind.AGENT, ActorKind.SYSTEM
AGENT_NAME = "intake_agent"
SENTINEL = "TEST-sentinel-p3w6"
# Distinct amounts, so each answer's value can be told apart in the views.
RENT_CENTS = 5_381_029
CORRECTED_RENT_CENTS = 6_204_917
UTILITIES_CENTS = 4_719_386
SENTINEL_NUMBERS = (RENT_CENTS, CORRECTED_RENT_CENTS, UTILITIES_CENTS)
DRAFT_STEPS = ("ready", "submitted", "awaiting", "answered")


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents, "currency": "EUR"}}


@dataclass
class CaseFile:
    """The user built by `_build_case_file` and the ids the later steps need."""

    user_id: UUID
    rent_fact_id: UUID
    draft_id: UUID


class Steps:
    """Checks that each step wrote exactly the expected events, with the right actor."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self.seen = 0

    async def expect(self, user_id: UUID, *events: tuple[str, ActorKind, str]) -> None:
        stored = await self.api.events(user_id)
        new = [(e.command, e.actor_kind, e.actor_id) for e in stored[self.seen :]]
        assert new == list(events)
        self.seen = len(stored)


async def _user_id(api: Api) -> UUID:
    async with api.services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(api.sub)
    assert user is not None
    api.user_ids.append(user.id)
    return user.id


def _facts(view: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The file view's facts by key; at most one confirmed or proposed fact per key here."""
    return {fact["key"]: fact for fact in view["facts"]}


def _ref(result: dict[str, Any], type: str) -> UUID:
    (ref,) = [ref for ref in result["objects"] if ref["type"] == type]
    return UUID(ref["id"])


async def _build_case_file(api: Api, steps: Steps) -> CaseFile:
    # The first request with a new subject registers the user, as the system.
    await api.get("/v1/now")
    user_id = await _user_id(api)
    me = str(user_id)
    await steps.expect(user_id, ("register_user", SYSTEM, "first_sign_in"))

    answers = [
        {"key": "housing.type", "value": {"type": "code", "value": "rental"}},
        {"key": "housing.rent_monthly", "value": _money(RENT_CENTS)},
        {"key": "household.adults", "value": {"type": "integer", "value": 1}},
        {"key": "situation.main", "value": {"type": "code", "value": "unemployed"}},
    ]
    await api.command("answer_onboarding", {"answers": answers})
    await steps.expect(user_id, ("answer_onboarding", USER, me))
    facts = _facts(await api.get("/v1/file"))
    assert {facts[a["key"]]["status"] for a in answers} == {"confirmed"}
    rent_id = UUID(facts["housing.rent_monthly"]["id"])

    # An agent read the utilities from a document: a proposed fact and an inbox finding.
    agent_answer = {
        "answers": [{"key": "housing.utilities_monthly", "value": _money(UTILITIES_CENTS)}]
    }
    result = await dispatch(
        api.services,
        "answer_onboarding",
        agent_answer,
        actor=Actor.agent(AGENT_NAME),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    await steps.expect(user_id, ("answer_onboarding", AGENT, AGENT_NAME))
    proposed_id = next(ref.id for ref in result.objects if ref.type == "fact")
    utilities = _facts(await api.get("/v1/file"))["housing.utilities_monthly"]
    assert (utilities["id"], utilities["status"]) == (str(proposed_id), "proposed")
    # Shown as the user's value once confirmed (task 1.6); its provenance names the agent.
    (step, *_) = (await api.get(f"/v1/provenance/fact/{proposed_id}"))["chain"]
    assert (step["source"], step["origin"]["actor_kind"]) == ("agent_proposal", "agent")
    (finding,) = (await api.get("/v1/now"))["findings"]
    assert (finding["kind"], finding["related_objects"]) == (
        "agent_proposal",
        [{"type": "fact", "id": str(proposed_id)}],
    )

    await api.command("confirm_fact", {"fact_id": str(proposed_id)})
    await steps.expect(user_id, ("confirm_fact", USER, me))
    utilities = _facts(await api.get("/v1/file"))["housing.utilities_monthly"]
    assert (utilities["status"], utilities["value"]) == ("confirmed", _money(UTILITIES_CENTS))
    assert (await api.get("/v1/now"))["findings"] == []

    result = await api.command(
        "correct_fact", {"fact_id": str(rent_id), "value": _money(CORRECTED_RENT_CENTS)}
    )
    await steps.expect(user_id, ("correct_fact", USER, me))
    rent = _facts(await api.get("/v1/file"))["housing.rent_monthly"]
    assert (rent["status"], rent["value"]) == ("confirmed", _money(CORRECTED_RENT_CENTS))
    assert rent["supersedes_id"] == str(rent_id)
    corrected_id = UUID(rent["id"])

    source = {"type": "fact", "id": str(corrected_id)}
    result = await api.command("create_draft", {"type": "change_report", "source_object": source})
    await steps.expect(user_id, ("create_draft", USER, me))
    draft_id = _ref(result, "draft")

    fields = {"reason": f"The rent went up. {SENTINEL}", "changed_on": "2026-09-01"}
    await api.command("update_draft_fields", {"draft_id": str(draft_id), "fields": fields})
    await steps.expect(user_id, ("update_draft_fields", USER, me))

    for status in DRAFT_STEPS:
        await api.command("advance_draft_status", {"draft_id": str(draft_id), "status": status})
        await steps.expect(user_id, ("advance_draft_status", USER, me))
    (draft,) = (await api.get("/v1/drafts"))["drafts"]
    assert (draft["id"], draft["status"], draft["fields"]) == (str(draft_id), "answered", fields)

    return CaseFile(user_id=user_id, rent_fact_id=corrected_id, draft_id=draft_id)


async def _ciphertexts(api: Api, user_id: UUID) -> list[tuple[str, str, UUID, bytes]]:
    """Encrypted fact values, draft fields and finding payloads as stored."""
    found = []
    async with api.services.session_factory() as session:
        for table, column in (("facts", "value"), ("drafts", "fields"), ("findings", "payload")):
            rows = await session.execute(
                text(f"SELECT id, {column} FROM {table} WHERE user_id = :id"), {"id": user_id}
            )
            found.extend((table, column, row_id, bytes(blob)) for row_id, blob in rows.all())
    return found


async def _data_key(api: Api, user_id: UUID) -> DataKey | None:
    async with api.services.session_factory() as session:
        wrapped = await UserKeyRepository(session).get(user_id)
    if wrapped is None:
        return None
    return api.services.key_provider.unwrap(wrapped.wrapped, wrapped.key_version, user_id)


async def _owned_rows(api: Api, user_id: UUID) -> dict[str, int]:
    counts = {}
    async with api.services.session_factory() as session:
        for table in Base.metadata.sorted_tables:
            if "user_id" in table.c:
                result = await session.execute(
                    text(f"SELECT count(*) FROM {table.name} WHERE user_id = :id"),
                    {"id": user_id},
                )
                counts[table.name] = result.scalar_one()
    return counts


async def test_phase1_flow(api: Api) -> None:
    steps = Steps(api)
    case = await _build_case_file(api, steps)
    me = str(case.user_id)

    exported = await api.command("export_case_file", {})
    await steps.expect(case.user_id, ("export_case_file", USER, me))
    bundle = exported["bundle"]
    assert bundle["user"]["id"] == me
    # The export lists the events up to and including its own.
    assert [e["id"] for e in bundle["events"]] == [
        str(e.id) for e in await api.events(case.user_id)
    ]
    assert {d["id"] for d in bundle["objects"]["drafts"]} == {str(case.draft_id)}
    assert len(bundle["objects"]["facts"]) == 6  # five confirmed, one superseded

    # Readable with the user's key before the deletion, so the check after it isn't vacuous.
    captured = await _ciphertexts(api, case.user_id)
    assert len(captured) == 8  # six facts, one draft, the agent's proposal
    key = await _data_key(api, case.user_id)
    assert key is not None
    plaintexts = {
        FieldCipher(key, case.user_id).decrypt(table, column, row_id, blob)
        for table, column, row_id, blob in captured
    }
    assert f'"cents":{CORRECTED_RENT_CENTS}'.encode() in b"".join(plaintexts)
    assert SENTINEL.encode() in b"".join(plaintexts)

    await api.command("delete_account", {"confirm": True})

    # Only the tombstone user and its one deletion event remain; the key is gone.
    async with api.services.session_factory() as session:
        user = await UserRepository(session).get(case.user_id)
    assert user is not None and user.status == "deleted" and user.keycloak_sub is None
    assert await _data_key(api, case.user_id) is None
    events = await api.events(case.user_id)
    assert [(e.command, e.actor_kind, e.actor_id) for e in events] == [("delete_account", USER, me)]
    assert events[0].payload_hash is None
    owned = await _owned_rows(api, case.user_id)
    assert owned == {table: (1 if table == "events" else 0) for table in owned}

    # Without the wrapped key the captured ciphertexts are unreadable. The same subject signing
    # in again gets a new, empty user with a new key, which doesn't open them either.
    view = await api.get("/v1/file")
    assert view["facts"] == []
    new_user_id = await _user_id(api)
    assert new_user_id != case.user_id
    new_key = await _data_key(api, new_user_id)
    assert new_key is not None
    for table, column, row_id, blob in captured:
        for user_id in (case.user_id, new_user_id):
            with pytest.raises(DecryptionError):
                FieldCipher(new_key, user_id).decrypt(table, column, row_id, blob)


# COPY's text format writes bytea as `\\x` and hex. The hex could hold a run of digits by chance,
# and so could a uuid, so the amounts are searched for with both taken out; the bytea values are
# searched again decoded, which finds a plaintext stored in a bytea column.
_BYTEA = re.compile(rb"\\\\x([0-9a-f]*)")
_UUID = re.compile(rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


async def _copy_table(api: Api, table: str) -> bytes:
    chunks = []
    async with api.services.session_factory() as session:
        connection = await session.connection()
        raw = await connection.get_raw_connection()
        psycopg_connection: Any = raw.driver_connection
        # Table names come from the catalog, never from input.
        statement = f"COPY {table} TO STDOUT"
        async with psycopg_connection.cursor() as cursor, cursor.copy(statement) as copy:
            async for data in copy:
                chunks.append(bytes(data))
    return b"".join(chunks)


async def _public_tables(api: Api) -> list[str]:
    async with api.services.session_factory() as session:
        result = await session.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
            )
        )
        return list(result.scalars())


async def test_no_sentinel_in_a_dump_of_every_table(api: Api) -> None:
    case = await _build_case_file(api, Steps(api))
    exported = await api.command("export_case_file", {})
    # The sentinels really are in the case file: the decrypted export shows them.
    bundle = str(exported["bundle"])
    assert SENTINEL in bundle
    assert all(str(number) in bundle for number in SENTINEL_NUMBERS)

    # Every table, not only the app's: Procrastinate's job arguments would leak too.
    tables = await _public_tables(api)
    assert {table.name for table in Base.metadata.sorted_tables} <= set(tables)
    assert "procrastinate_jobs" in tables
    dumps = {table: await _copy_table(api, table) for table in tables}

    assert str(case.user_id).encode() in dumps["facts"]
    assert _BYTEA.findall(dumps["facts"]), "the bytea pattern no longer matches COPY output"
    sentinels = [SENTINEL.encode(), *(str(number).encode() for number in SENTINEL_NUMBERS)]
    for table, dump in dumps.items():
        text_only = _UUID.sub(b"", _BYTEA.sub(b"", dump))
        decoded = [bytes.fromhex(match.decode()) for match in _BYTEA.findall(dump)]
        for sentinel in sentinels:
            assert sentinel not in text_only, (table, sentinel)
            assert not any(sentinel in value for value in decoded), (table, sentinel)
        assert SENTINEL.encode() not in dump, table
