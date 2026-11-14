"""Migration 0012 (task 11.3; ADR-0033): `chat_messages.agent`, not null, `chat` for the messages
stored before it. Downgraded and upgraded on the test database."""

import psycopg
from alembic import command
from alembic.config import Config

from raindeer.domain.ids import new_id


def _agent_column(database_url: str) -> tuple[str, ...] | None:
    """(is_nullable,) of `chat_messages.agent`, or None without the column."""
    with psycopg.connect(database_url) as connection:
        row = connection.execute(
            "SELECT is_nullable FROM information_schema.columns"
            " WHERE table_name = 'chat_messages' AND column_name = 'agent'"
        ).fetchone()
    return None if row is None else tuple(row)


# A made-up statute, so the section version the citation needs is this test's alone.
STATUTE = "TEST-0012/2026"


def _seed(database_url: str, agents: dict[str, str], cited: str) -> str:
    """A TEST user, one event, one message per agent and a citation owned by `cited` (bytes for
    the encrypted columns: the database doesn't read them). Returns the user's id."""
    user_id, event_id = str(new_id()), str(new_id())
    document_id, section_id, version_id = str(new_id()), str(new_id()), str(new_id())
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO users (id, keycloak_sub, locale, plain_language, email_reminders, status,"
            " created_at, updated_at) VALUES (%s, %s, 'fi', false, true, 'active', now(), now())",
            (user_id, f"TEST-{user_id}"),
        )
        connection.execute(
            "INSERT INTO events (id, user_id, command, actor_kind, actor_id, correlation_id,"
            " result, created_at) VALUES (%s, %s, 'post_chat_message', 'user', %s, %s, '[]',"
            " now())",
            (event_id, user_id, user_id, str(new_id())),
        )
        for message_id, agent in agents.items():
            connection.execute(
                "INSERT INTO chat_messages (id, user_id, thread_id, role, content, tool_calls,"
                " status, created_at, updated_at, origin_event_id, agent) VALUES"
                " (%s, %s, %s, 'user', 'TEST', 'TEST', 'complete', now(), now(), %s, %s)",
                (message_id, user_id, str(new_id()), event_id, agent),
            )
        connection.execute(
            "INSERT INTO legal_documents (id, statute_id, type, title_fin, title_swe,"
            " benefit_tags, created_at, updated_at) VALUES (%s, %s, 'act', 'TEST', 'TEST',"
            " '{}', now(), now())",
            (document_id, STATUTE),
        )
        connection.execute(
            "INSERT INTO legal_sections (id, document_id, section_key, label, created_at,"
            " updated_at) VALUES (%s, %s, '1', '1 §', now(), now())",
            (section_id, document_id),
        )
        connection.execute(
            "INSERT INTO section_versions (id, section_id, language, original_version,"
            " subsections, content_hash, valid_from, validity_uncertain, temporary, repealed,"
            " created_at, updated_at) VALUES (%s, %s, 'fin', 'TEST', '[]', 'TEST',"
            " '2026-01-01', false, false, false, now(), now())",
            (version_id, section_id),
        )
        connection.execute(
            "INSERT INTO citations (id, user_id, owner_type, owner_id, section_version_id,"
            " claim, verifier_alias, status, created_at, updated_at, origin_event_id) VALUES"
            " (%s, %s, 'chat_message', %s, %s, 'TEST', 'raindeer-verify', 'verified', now(),"
            " now(), %s)",
            (str(new_id()), user_id, cited, version_id, event_id),
        )
    return user_id


def _citations(database_url: str, user_id: str) -> int:
    with psycopg.connect(database_url) as connection:
        row = connection.execute(
            "SELECT count(*) FROM citations WHERE user_id = %s", (user_id,)
        ).fetchone()
    assert row is not None
    return int(row[0])


def _messages(database_url: str, user_id: str) -> dict[str, str | None]:
    with psycopg.connect(database_url) as connection:
        has_agent = _agent_column(database_url) is not None
        column = "agent" if has_agent else "NULL"
        rows = connection.execute(
            f"SELECT id::text, {column} FROM chat_messages WHERE user_id = %s", (user_id,)
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def _remove(database_url: str, user_id: str) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute("DELETE FROM citations WHERE user_id = %s", (user_id,))
        connection.execute(
            "DELETE FROM section_versions WHERE section_id IN (SELECT s.id FROM legal_sections s"
            " JOIN legal_documents d ON d.id = s.document_id WHERE d.statute_id = %s)",
            (STATUTE,),
        )
        connection.execute(
            "DELETE FROM legal_sections WHERE document_id IN"
            " (SELECT id FROM legal_documents WHERE statute_id = %s)",
            (STATUTE,),
        )
        connection.execute("DELETE FROM legal_documents WHERE statute_id = %s", (STATUTE,))
        connection.execute("DELETE FROM chat_messages WHERE user_id = %s", (user_id,))
        connection.execute("DELETE FROM events WHERE user_id = %s", (user_id,))
        connection.execute("DELETE FROM users WHERE id = %s", (user_id,))


def test_the_migration_downgrades_and_upgrades(
    migrated_database: str, alembic_config: Config
) -> None:
    chat, what_if = str(new_id()), str(new_id())
    user_id = _seed(migrated_database, {chat: "chat", what_if: "what_if"}, cited=what_if)
    try:
        seeded_citations = _citations(migrated_database, user_id)
        command.downgrade(alembic_config, "0011")
        try:
            downgraded_column = _agent_column(migrated_database)
            downgraded = _messages(migrated_database, user_id)
            downgraded_citations = _citations(migrated_database, user_id)
        finally:
            command.upgrade(alembic_config, "head")
        upgraded_column = _agent_column(migrated_database)
        upgraded = _messages(migrated_database, user_id)
    finally:
        _remove(migrated_database, user_id)

    # Without the column a What if message would read as a chat message: the downgrade deletes it.
    assert (downgraded_column, downgraded) == (None, {chat: None})
    # ...and the citations it owned.
    assert (seeded_citations, downgraded_citations) == (1, 0)
    # Every message stored before 0012 is a chat message.
    assert (upgraded_column, upgraded) == (("NO",), {chat: "chat"})
