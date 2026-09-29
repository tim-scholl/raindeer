"""Repositories: domain object in, equal object out, for every table."""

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
    make_finding,
    make_user,
    seed_owner,
)
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.models import Base
from raindeer.db.repositories import (
    DraftRepository,
    EventRepository,
    FactRepository,
    NotFoundError,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.ids import new_id
from raindeer.domain.statuses import DraftStatus, FactStatus, UserStatus
from raindeer.security.keys import generate_data_key

NOT_CASE_TABLES = {"users", "user_keys", "events"}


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
