"""dismiss_document (task 13.1, user only): a failed document leaves Now's attention list.

The mark is `documents.attention_dismissed_at`, read through `DocumentRepository` and never part
of the domain `Document`. Test documents only.
"""

from datetime import timedelta
from uuid import UUID

import pytest
from command_support import (
    NOW,
    FixedClock,
    read_documents,
    read_events,
    register,
    seed_document,
    user_key,
)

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
from raindeer.domain.models import Document
from raindeer.domain.statuses import DocumentStatus
from raindeer.security.crypto import FieldCipher


@pytest.fixture
async def user_id(services: CommandServices) -> UUID:
    return await register(services)


async def _run(
    services: CommandServices, user_id: UUID, name: str, document_id: UUID
) -> CommandResult:
    return await dispatch(
        services,
        name,
        {"document_id": str(document_id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def _document(services: CommandServices, user_id: UUID, document_id: UUID) -> Document:
    (document,) = [d for d in await read_documents(services, user_id) if d.id == document_id]
    return document


async def _dismissed(services: CommandServices, user_id: UUID) -> dict[UUID, object]:
    """The repository's reading of the mark: document id to when it was set."""
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DocumentRepository(session, cipher).attention_dismissed()


async def test_dismissing_a_failed_document_marks_it_at_the_commands_time(
    services: CommandServices, user_id: UUID
) -> None:
    failed = await seed_document(services, user_id, DocumentStatus.FAILED)

    result = await _run(services, user_id, "dismiss_document", failed.id)

    assert [(r.id, r.status) for r in result.objects] == [(failed.id, "failed")]
    assert await _dismissed(services, user_id) == {failed.id: NOW}
    # Status, reason, type and updated_at stay as intake left them.
    assert await _document(services, user_id, failed.id) == failed


async def test_a_repeat_changes_nothing(services: CommandServices, user_id: UUID) -> None:
    failed = await seed_document(services, user_id, DocumentStatus.FAILED)
    await _run(services, user_id, "dismiss_document", failed.id)
    assert isinstance(services.clock, FixedClock)
    services.clock.value = NOW + timedelta(hours=1)

    result = await _run(services, user_id, "dismiss_document", failed.id)

    assert [r.id for r in result.objects] == [failed.id]
    assert await _dismissed(services, user_id) == {failed.id: NOW}
    assert await _document(services, user_id, failed.id) == failed


@pytest.mark.parametrize(
    "status", [s for s in DocumentStatus if s is not DocumentStatus.FAILED], ids=lambda s: s.value
)
async def test_every_other_status_is_refused_as_not_failed(
    services: CommandServices, user_id: UUID, status: DocumentStatus
) -> None:
    document = await seed_document(services, user_id, status)
    events = len(await read_events(services, user_id))

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, user_id, "dismiss_document", document.id)

    assert refused.value.errors == [{"loc": ["document_id"], "type": "not_failed"}]
    assert await _dismissed(services, user_id) == {}
    assert len(await read_events(services, user_id)) == events


async def test_another_users_document_is_not_found(
    services: CommandServices, user_id: UUID
) -> None:
    other = await register(services, "other")
    theirs = await seed_document(services, other, DocumentStatus.FAILED)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, user_id, "dismiss_document", theirs.id)
    assert await _dismissed(services, other) == {}


async def test_a_retry_clears_the_mark_so_a_new_failure_shows_again(
    services: CommandServices, user_id: UUID
) -> None:
    failed = await seed_document(services, user_id, DocumentStatus.FAILED)
    await _run(services, user_id, "dismiss_document", failed.id)

    await _run(services, user_id, "retry_document", failed.id)

    assert await _dismissed(services, user_id) == {}
    assert (await _document(services, user_id, failed.id)).status is DocumentStatus.RECEIVED


async def test_the_command_is_for_users_only(services: CommandServices, user_id: UUID) -> None:
    failed = await seed_document(services, user_id, DocumentStatus.FAILED)

    with pytest.raises(ActorNotPermittedError):
        await dispatch(
            services,
            "dismiss_document",
            {"document_id": str(failed.id)},
            actor=Actor.agent("explainer"),
            user_id=user_id,
            idempotency_key=new_id(),
        )
