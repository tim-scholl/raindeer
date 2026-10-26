"""Repositories: domain object in, equal object out, for every table."""

from datetime import timedelta

import pytest
from case_samples import (
    CASE_REPOSITORIES,
    CASE_SAMPLES,
    LATER,
    NOW,
    TEST_PROVIDER,
    make_decision,
    make_draft,
    make_event,
    make_fact,
    make_finding,
    make_notification,
    make_user,
    seed_owner,
)
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models import Base
from raindeer.db.repositories import (
    DraftRepository,
    EventRepository,
    FactRepository,
    FindingRepository,
    NotFoundError,
    NotificationRepository,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import NotificationChannel
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DraftStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    UserStatus,
)
from raindeer.security.keys import generate_data_key

NOT_CASE_TABLES = {
    "users",
    "user_keys",
    "events",
    # The legal corpus: public, owned by no user (ADR-0020); tests/db/test_db_corpus.py.
    "legal_documents",
    "legal_versions",
    "legal_sections",
    "section_versions",
    "section_version_sources",
    "section_refs",
    "chunks",
    "parameters",
    "corpus_events",
}


def test_every_case_table_has_a_repository_and_a_sample() -> None:
    case_tables = set(Base.metadata.tables) - NOT_CASE_TABLES
    assert set(CASE_REPOSITORIES) == case_tables
    assert set(CASE_SAMPLES) == case_tables
    for table, repository in CASE_REPOSITORIES.items():
        assert repository.table.name == table


@pytest.mark.parametrize("table", CASE_SAMPLES)
async def test_round_trip(session: AsyncSession, table: str) -> None:
    owner = await seed_owner(session)
    sample = CASE_SAMPLES[table](owner)
    repository = CASE_REPOSITORIES[table](session, owner.cipher)

    await repository.add(sample)

    assert await repository.get(sample.id) == sample
    assert await repository.get_for_update(sample.id) == sample
    assert sample in await repository.list()


@pytest.mark.parametrize("table", CASE_SAMPLES)
async def test_update_round_trip(session: AsyncSession, table: str) -> None:
    owner = await seed_owner(session)
    sample = CASE_SAMPLES[table](owner)
    repository = CASE_REPOSITORIES[table](session, owner.cipher)
    await repository.add(sample)
    changed = sample.evolve(updated_at=LATER)

    await repository.update(changed)

    assert await repository.get(sample.id) == changed


async def test_update_keeps_id_owner_and_created_at(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    fact = CASE_SAMPLES["facts"](owner)
    await repository.add(fact)

    await repository.update(fact.evolve(created_at=LATER, updated_at=LATER))

    stored = await repository.get(fact.id)
    assert stored is not None
    assert stored.created_at == fact.created_at
    assert stored.updated_at == LATER


async def test_update_re_encrypts_changed_values(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = DraftRepository(session, owner.cipher)
    draft = make_draft(owner).evolve(status=DraftStatus.DRAFTING, submitted_at=None)
    await repository.add(draft)
    changed = draft.evolve(fields={"reason": "changed"}, body=None, updated_at=LATER)

    await repository.update(changed)

    assert await repository.get(draft.id) == changed


async def test_empty_optional_values_round_trip(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    samples = {
        "decisions": make_decision(owner).evolve(
            amount=None, period=None, appeal=None, sent_date=None
        ),
        "findings": make_finding(owner).evolve(title=None, body=None, related_objects=()),
        "drafts": make_draft(owner).evolve(body=None, translation=None, source_object=None),
    }
    for table, sample in samples.items():
        repository = CASE_REPOSITORIES[table](session, owner.cipher)
        await repository.add(sample)
        assert await repository.get(sample.id) == sample


async def test_list_filters_by_status(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    proposed = CASE_SAMPLES["facts"](owner)
    confirmed = CASE_SAMPLES["facts"](owner).evolve(status=FactStatus.CONFIRMED)
    await repository.add(proposed)
    await repository.add(confirmed)

    assert await repository.list(status=FactStatus.CONFIRMED) == [confirmed]
    assert await repository.list() == [proposed, confirmed]


async def test_fact_pointing_to_the_fact_it_replaced_round_trips(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    earlier = make_fact(owner).evolve(status=FactStatus.SUPERSEDED)
    later = make_fact(owner).evolve(status=FactStatus.CONFIRMED, supersedes_id=earlier.id)
    await repository.add(earlier)

    await repository.add(later)

    assert await repository.get(later.id) == later


async def test_open_facts_for_a_key(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    other = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    by_status = {status: make_fact(owner).evolve(status=status) for status in FactStatus}
    for fact in by_status.values():
        await repository.add(fact)
    another_key = make_fact(owner).evolve(
        key="housing.utilities_monthly", status=FactStatus.CONFIRMED
    )
    await repository.add(another_key)
    await FactRepository(session, other.cipher).add(
        make_fact(other).evolve(status=FactStatus.CONFIRMED)
    )

    found = await repository.list_open_for_update("housing.rent_monthly")

    assert found == [by_status[FactStatus.PROPOSED], by_status[FactStatus.CONFIRMED]]
    assert await repository.list_open_for_update("housing.type") == []


async def test_new_findings_about_an_object(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    other = await seed_owner(session)
    repository = FindingRepository(session, owner.cipher)
    about = ObjectRef(type=ObjectType.FACT, id=new_id())
    elsewhere = ObjectRef(type=ObjectType.DOCUMENT, id=owner.document_id)
    matching = make_finding(owner).evolve(related_objects=(elsewhere, about))
    closed = make_finding(owner).evolve(related_objects=(about,), status=FindingStatus.ACCEPTED)
    unrelated = make_finding(owner).evolve(related_objects=(elsewhere,))
    same_id_other_type = make_finding(owner).evolve(
        related_objects=(ObjectRef(type=ObjectType.DEADLINE, id=about.id),)
    )
    for finding in (matching, closed, unrelated, same_id_other_type):
        await repository.add(finding)
    await FindingRepository(session, other.cipher).add(
        make_finding(other).evolve(related_objects=(about,))
    )

    assert await repository.list_new_about_for_update(about) == [matching]


async def test_a_notification_already_scheduled_is_not_added_again(
    session: AsyncSession,
) -> None:
    owner = await seed_owner(session)
    repository = NotificationRepository(session, owner.cipher)
    first = make_notification(owner)
    # The same object, channel and time; a cancelled row still holds its place (ADR-0019).
    again = make_notification(owner).evolve(object_ref=first.object_ref)
    cancelled = make_notification(owner).evolve(
        object_ref=first.object_ref, send_at=LATER + timedelta(days=1)
    )
    await repository.add(cancelled.evolve(status=NotificationStatus.CANCELLED))
    # Another channel at the same time is another notification.
    in_app = again.evolve(channel=NotificationChannel.IN_APP)

    assert await repository.add_if_absent(first) is True
    assert await repository.add_if_absent(again) is False
    assert await repository.add_if_absent(cancelled) is False
    assert await repository.add_if_absent(in_app) is True

    assert await repository.list() == [
        first,
        in_app,
        cancelled.evolve(status=NotificationStatus.CANCELLED),
    ]


async def test_scheduled_notifications_about_an_object(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    other = await seed_owner(session)
    repository = NotificationRepository(session, owner.cipher)
    about = ObjectRef(type=ObjectType.DEADLINE, id=new_id())
    matching = make_notification(owner).evolve(object_ref=about)
    sent = make_notification(owner).evolve(
        object_ref=about, send_at=NOW, sent_at=NOW, status=NotificationStatus.SENT
    )
    cancelled = make_notification(owner).evolve(
        object_ref=about,
        channel=NotificationChannel.IN_APP,
        send_at=NOW,
        status=NotificationStatus.CANCELLED,
    )
    elsewhere = make_notification(owner)
    same_id_other_type = make_notification(owner).evolve(
        object_ref=ObjectRef(type=ObjectType.OBLIGATION, id=about.id)
    )
    for notification in (matching, sent, cancelled, elsewhere, same_id_other_type):
        await repository.add(notification)
    await NotificationRepository(session, other.cipher).add(
        make_notification(other).evolve(object_ref=about)
    )

    assert await repository.list_scheduled_about_for_update(about) == [matching]


async def test_update_of_a_missing_row_raises(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)

    with pytest.raises(NotFoundError):
        await repository.update(CASE_SAMPLES["facts"](owner))


async def test_objects_of_another_user_are_refused(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    other = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)

    with pytest.raises(ValueError, match="user"):
        await repository.add(CASE_SAMPLES["facts"](other))


async def test_user_round_trip(session: AsyncSession) -> None:
    repository = UserRepository(session)
    user = make_user(event_id=None)

    await repository.add(user)

    assert await repository.get(user.id) == user
    assert user.keycloak_sub is not None
    assert await repository.get_by_keycloak_sub(user.keycloak_sub) == user
    assert await repository.get_for_update(user.id) == user


async def test_user_tombstone_round_trip(session: AsyncSession) -> None:
    repository = UserRepository(session)
    user = make_user(event_id=None)
    await repository.add(user)
    tombstone = user.evolve(
        keycloak_sub=None,
        locale=None,
        plain_language=None,
        email_reminders=None,
        status=UserStatus.DELETED,
        deleted_at=LATER,
        updated_at=LATER,
        origin_event_id=None,
    )

    await repository.update(tombstone)

    assert await repository.get(user.id) == tombstone


async def test_user_key_round_trip(session: AsyncSession) -> None:
    user = make_user(event_id=None)
    await UserRepository(session).add(user)
    repository = UserKeyRepository(session)
    dek = generate_data_key()
    wrapped = TEST_PROVIDER.wrap(dek, user.id)

    await repository.add(user.id, wrapped)

    assert await repository.get(user.id) == wrapped
    assert await repository.get(new_id()) is None
    stored = await repository.get(user.id)
    assert stored is not None
    assert TEST_PROVIDER.unwrap(stored.wrapped, stored.key_version, user.id) == dek


async def test_event_round_trip(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = EventRepository(session, owner.user_id)
    event = make_event(owner.user_id, command="update_preferences")
    tombstone_event = make_event(owner.user_id, command="delete_account").evolve(
        idempotency_key=None, payload_hash=None, result=(), created_at=NOW
    )

    await repository.add(event)
    await repository.add(tombstone_event)

    assert await repository.get(event.id) == event
    assert await repository.get(tombstone_event.id) == tombstone_event
    assert event.idempotency_key is not None
    found = await repository.get_by_idempotency_key("update_preferences", event.idempotency_key)
    assert found == event
    assert await repository.get_by_idempotency_key("register_user", event.idempotency_key) is None
    assert [e.id for e in await repository.list()][-2:] == [event.id, tombstone_event.id]


async def test_events_of_another_user_are_refused(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    other = await seed_owner(session)

    with pytest.raises(ValueError, match="user"):
        await EventRepository(session, owner.user_id).add(make_event(other.user_id))
