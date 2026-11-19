"""A stored row that fails validation reveals no decrypted value (AGENTS.md rule 6; task 9.5)."""

import logging
import traceback
from uuid import UUID

import pytest
from case_samples import SENTINEL, SENTINEL_CENTS, make_fact, seed_owner
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.codec import canonical_json
from raindeer.db.repositories import FactRepository, StoredRowError


async def _store_unreadable_fact(session: AsyncSession) -> tuple[FactRepository, UUID]:
    """A fact whose decrypted value is the wrong shape and holds the sentinel. Returns the
    repository and the fact's id."""
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    fact = make_fact(owner)
    await repository.add(fact)
    # Valid ciphertext for this place, so decryption succeeds and validation is what fails.
    broken = {"type": "money", "value": {"cents": SENTINEL, "currency": SENTINEL}}
    blob = owner.cipher.encrypt("facts", "value", fact.id, canonical_json(broken))
    await session.execute(
        update(repository.table).where(repository.table.c.id == fact.id).values(value=blob)
    )
    return repository, fact.id


async def test_a_row_failing_validation_raises_without_its_values(
    session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    repository, fact_id = await _store_unreadable_fact(session)

    with pytest.raises(StoredRowError) as caught:
        await repository.get(fact_id)
    error = caught.value

    # The error names the table, the row and the failing field, so the problem can be found.
    assert "facts" in str(error)
    assert str(fact_id) in str(error)
    assert "value" in str(error)

    # Raised outside the `except` that caught Pydantic's error, so nothing chains to it.
    assert error.__cause__ is None
    assert error.__context__ is None

    logging.getLogger("test.stored_row").error("stored row unreadable", exc_info=error)
    rendered = [
        str(error),
        repr(error),
        "".join(traceback.format_exception(error)),
        caplog.text,
    ]
    for text in rendered:
        assert SENTINEL not in text
        assert str(SENTINEL_CENTS) not in text
