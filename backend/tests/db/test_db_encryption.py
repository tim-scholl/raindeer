"""Raw rows: encrypted columns hold only ciphertext, and no sentinel appears in plaintext."""

from typing import Any

import pytest
from case_samples import (
    CASE_REPOSITORIES,
    CASE_SAMPLES,
    SENTINEL,
    SENTINEL_CENTS,
    make_fact,
    seed_owner,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.codec import canonical_json
from raindeer.db.repositories import FactRepository
from raindeer.security.crypto import FORMAT_V1, DecryptionError

# The plan's † columns plus the ones added by the ADR-0009 amendment of 2026-09-29.
ENCRYPTED_COLUMNS = {
    "extractions": {"payload", "validation_errors"},
    "facts": {"value"},
    "decisions": {"amount", "income_basis_monthly"},
    "benefits": {"amount_monthly", "trace"},
    "deadlines": {"rule_inputs"},
    "findings": {"payload", "title", "body"},
    "scenarios": {"inputs", "results"},
    "drafts": {"fields", "body", "translation", "drafted"},
    "citations": {"claim"},
    "chat_messages": {"content", "tool_calls"},
    "explanations": {"content"},
}
# Format byte, nonce and tag; the ciphertext itself is at least one byte of JSON.
MIN_CIPHERTEXT_BYTES = 1 + 12 + 16 + 1


async def _raw_rows(session: AsyncSession, table: str, user_id: Any) -> list[Any]:
    # Table names come from the constants above, never from input.
    result = await session.execute(
        text(f"SELECT * FROM {table} WHERE user_id = :user_id"), {"user_id": user_id}
    )
    return list(result.mappings())


async def test_bytea_columns_are_exactly_the_encrypted_ones(session: AsyncSession) -> None:
    result = await session.execute(
        text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type = 'bytea'"
        )
    )
    found: dict[str, set[str]] = {}
    for table, column in result.all():
        found.setdefault(table, set()).add(column)

    expected = {**ENCRYPTED_COLUMNS, "user_keys": {"wrapped_dek"}, "events": {"payload_hash"}}
    assert found == expected


def test_repositories_declare_the_encrypted_columns() -> None:
    for table, repository in CASE_REPOSITORIES.items():
        assert repository.encrypted_columns == ENCRYPTED_COLUMNS.get(table, set()), table


async def test_raw_rows_hold_only_ciphertext(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    samples = {}
    for table, build in CASE_SAMPLES.items():
        samples[table] = build(owner)
        await CASE_REPOSITORIES[table](session, owner.cipher).add(samples[table])

    for table, columns in ENCRYPTED_COLUMNS.items():
        (row,) = [
            r
            for r in await _raw_rows(session, table, owner.user_id)
            if r["id"] == samples[table].id
        ]
        for column in columns:
            value = row[column]
            assert isinstance(value, bytes), (table, column)
            assert value[0] == FORMAT_V1, (table, column)
            assert len(value) >= MIN_CIPHERTEXT_BYTES, (table, column)
            # Encrypted under this exact place (ADR-0009 associated data), holding canonical JSON.
            plaintext = owner.cipher.decrypt(table, column, row["id"], value)
            assert plaintext == canonical_json(getattr(samples[table], column)), (table, column)


async def test_no_sentinel_in_any_raw_row(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    for table, build in CASE_SAMPLES.items():
        await CASE_REPOSITORIES[table](session, owner.cipher).add(build(owner))

    tables = [*CASE_SAMPLES, "events", "user_keys"]
    dumps = []
    for table in tables:
        result = await session.execute(
            text(f"SELECT row_to_json(t)::text FROM {table} t WHERE t.user_id = :user_id"),
            {"user_id": owner.user_id},
        )
        dumps.extend(result.scalars())
    result = await session.execute(
        text("SELECT row_to_json(t)::text FROM users t WHERE t.id = :user_id"),
        {"user_id": owner.user_id},
    )
    dumps.extend(result.scalars())

    assert len(dumps) > len(tables)
    for dump in dumps:
        assert SENTINEL not in dump
        assert str(SENTINEL_CENTS) not in dump


async def test_ciphertext_moved_to_another_row_does_not_decrypt(session: AsyncSession) -> None:
    owner = await seed_owner(session)
    repository = FactRepository(session, owner.cipher)
    first, second = make_fact(owner), make_fact(owner)
    await repository.add(first)
    await repository.add(second)

    await session.execute(
        text("UPDATE facts SET value = (SELECT value FROM facts WHERE id = :from) WHERE id = :to"),
        {"from": first.id, "to": second.id},
    )

    assert await repository.get(first.id) == first
    with pytest.raises(DecryptionError):
        await repository.get(second.id)
