"""User A's repositories never return, change or accept user B's rows."""

import pytest
from case_samples import CASE_REPOSITORIES, CASE_SAMPLES, LATER, make_event, seed_owner
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.repositories import EventRepository, NotFoundError


@pytest.mark.parametrize("table", CASE_SAMPLES)
async def test_case_repositories_are_scoped_to_one_user(session: AsyncSession, table: str) -> None:
    user_a = await seed_owner(session)
    user_b = await seed_owner(session)
    own = CASE_SAMPLES[table](user_a)
    foreign = CASE_SAMPLES[table](user_b)
    repository_a = CASE_REPOSITORIES[table](session, user_a.cipher)
    await repository_a.add(own)
    await CASE_REPOSITORIES[table](session, user_b.cipher).add(foreign)

    assert await repository_a.get(foreign.id) is None
    assert await repository_a.get_for_update(foreign.id) is None
    listed = await repository_a.list()
    assert own in listed
    assert {obj.user_id for obj in listed} == {user_a.user_id}

    # Relabelling B's object as A's doesn't reach B's row.
    with pytest.raises(NotFoundError):
        await repository_a.update(foreign.evolve(user_id=user_a.user_id, updated_at=LATER))
    with pytest.raises(ValueError, match="user"):
        await repository_a.update(foreign)


async def test_event_repository_is_scoped_to_one_user(session: AsyncSession) -> None:
    user_a = await seed_owner(session)
    user_b = await seed_owner(session)
    foreign = make_event(user_b.user_id, command="update_preferences")
    await EventRepository(session, user_b.user_id).add(foreign)
    repository_a = EventRepository(session, user_a.user_id)

    assert await repository_a.get(foreign.id) is None
    assert foreign.idempotency_key is not None
    assert (
        await repository_a.get_by_idempotency_key("update_preferences", foreign.idempotency_key)
        is None
    )
    assert {event.user_id for event in await repository_a.list()} == {user_a.user_id}
