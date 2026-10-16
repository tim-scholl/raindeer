"""register_document: a stored upload becomes a `received` document, once per file (ADR-0015).

The upload route (tests/commands/test_commands_uploads.py) stores the object and computes the
keyed hash; these tests check the command on its own.
"""

import asyncio
import secrets
from typing import Any
from uuid import UUID

import pytest
from command_support import NOW, Committed, read_events, register, user_key
from sqlalchemy.exc import IntegrityError

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    dispatch,
)
from raindeer.db.repositories import DocumentRepository
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ReceivedVia
from raindeer.domain.models import Document
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import DocumentStatus
from raindeer.security.crypto import FieldCipher
from raindeer.storage import document_key


def _input(**fields: Any) -> dict[str, Any]:
    return {
        "document_id": str(new_id()),
        "sha256": secrets.token_hex(32),
        "mime": "application/pdf",
        "pages": 2,
        **fields,
    }


async def _register(
    services: CommandServices, user_id: UUID, input: dict[str, Any], actor: Actor | None = None
) -> CommandResult:
    return await dispatch(
        services,
        "register_document",
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def _documents(services: CommandServices, user_id: UUID) -> list[Document]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DocumentRepository(session, cipher).list()


async def test_creates_a_received_document(services: CommandServices) -> None:
    user_id = await register(services)
    input = _input()

    result = await _register(services, user_id, input)

    document_id = UUID(input["document_id"])
    assert result.objects == (
        ResultRef(type=ObjectType.DOCUMENT, id=document_id, status=DocumentStatus.RECEIVED.value),
    )
    (document,) = await _documents(services, user_id)
    assert document.id == document_id
    assert document.status is DocumentStatus.RECEIVED
    assert document.type is DocumentType.UNCLASSIFIED
    assert document.sha256 == input["sha256"]
    assert document.mime == "application/pdf"
    assert document.pages == 2
    assert document.received_via is ReceivedVia.UPLOAD
    assert document.received_at == NOW
    assert document.storage_key == document_key(user_id, document_id)
    assert document.failure_reason is None
    assert document.origin_event_id == result.event_id
    assert (await read_events(services, user_id))[-1].command == "register_document"


async def test_the_same_file_again_returns_the_existing_document(services: CommandServices) -> None:
    user_id = await register(services)
    first = _input()
    await _register(services, user_id, first)

    again = await _register(services, user_id, _input(sha256=first["sha256"]))

    (document,) = await _documents(services, user_id)
    assert document.id == UUID(first["document_id"])
    assert [ref.id for ref in again.objects] == [document.id]
    # The repeated upload is recorded, pointing at the document it repeated.
    assert not again.replayed
    assert (await read_events(services, user_id))[-1].id == again.event_id


async def test_another_users_identical_file_is_a_separate_document(
    services: CommandServices,
) -> None:
    owner = await register(services)
    other = await register(services)
    # Real keyed hashes differ between users; the same value shows that uniqueness is per user.
    sha256 = secrets.token_hex(32)
    await _register(services, owner, _input(sha256=sha256))

    result = await _register(services, other, _input(sha256=sha256))

    (theirs,) = await _documents(services, other)
    assert [ref.id for ref in result.objects] == [theirs.id]
    assert len(await _documents(services, owner)) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"mime": "image/heic"},
        {"mime": "text/plain"},
        {"pages": 0},
        {"pages": 31},
        {"sha256": "A" * 64},
        {"sha256": "abc"},
        {"document_id": "not-a-uuid"},
        {"received_via": "email"},
    ],
)
async def test_refuses_invalid_input(services: CommandServices, fields: dict[str, Any]) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError):
        await _register(services, user_id, _input(**fields))

    assert await _documents(services, user_id) == []


async def test_an_agent_is_refused(services: CommandServices) -> None:
    user_id = await register(services)

    with pytest.raises(ActorNotPermittedError):
        await _register(services, user_id, _input(), actor=Actor.agent("intake"))


async def test_the_system_may_register(services: CommandServices) -> None:
    # Email intake (phase 8) registers documents as the system.
    user_id = await register(services)

    result = await _register(services, user_id, _input(), actor=Actor.system("intake"))

    assert len(result.objects) == 1


async def test_a_deleted_user_is_not_found(services: CommandServices) -> None:
    user_id = await register(services)
    await dispatch(
        services,
        "delete_account",
        {"confirm": True},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    with pytest.raises(ObjectNotFoundError):
        await _register(services, user_id, _input())


async def test_concurrent_uploads_of_one_file_give_one_document(committed: Committed) -> None:
    # Two uploads with their own ids and idempotency keys: the user lock orders them, and the
    # second finds the first's document.
    services = committed.services
    user_id = await register(services)
    committed.user_ids.append(user_id)
    sha256 = secrets.token_hex(32)

    results = await asyncio.gather(
        _register(services, user_id, _input(sha256=sha256)),
        _register(services, user_id, _input(sha256=sha256)),
    )

    (document,) = await _documents(services, user_id)
    assert [ref.id for result in results for ref in result.objects] == [document.id] * 2


async def test_a_taken_document_id_writes_nothing(services: CommandServices) -> None:
    # Ids come from the upload route (new UUIDv7s), so a taken one is a programming error,
    # not a refusal: the insert fails and nothing is written for the second user.
    owner = await register(services)
    other = await register(services)
    input = _input()
    await _register(services, owner, input)

    with pytest.raises(IntegrityError):
        await _register(services, other, _input(document_id=input["document_id"]))

    assert await _documents(services, other) == []
    assert [event.command for event in await read_events(services, other)] == ["register_user"]
