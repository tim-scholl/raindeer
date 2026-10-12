# ADR-0009: Per-user envelope encryption and account deletion

- Status: Accepted
- Date: 2026-09-28
- Amended: 2026-09-29 (field key derived from the DEK; more encrypted columns), 2026-10-01
  (deletion and export details), 2026-10-12 (files); see Amendments

## Context

The case file holds special-category and financial data. The plan marks the sensitive columns
(†) for encryption with a per-user data key wrapped by a master key, and says account deletion
destroys the key so leftover copies become unreadable. Phase 1 builds this. The details (formats,
where encryption happens, what deletion removes) must be fixed before the schema exists.

## Decision

**Keys.**
- `KeyProvider` interface: `wrap(dek) -> (wrapped, key_version)` and
  `unwrap(wrapped, key_version) -> dek`.
- Dev: `EnvKeyProvider` reads `RAINDEER_MASTER_KEY` (base64, exactly 32 bytes) from `.env`,
  key version 1. Production: cloud KMS behind the same interface (phase 9 or staging).
- Each user gets a random 32-byte data key (DEK), created by `register_user` and stored wrapped
  in `user_keys` (`user_id` unique, `wrapped_dek`, `key_version`). Wrapping is AES-256-GCM with
  the user id as associated data.
- `key_version` allows re-wrapping under a new master key; no rotation command in the MVP.

**Field encryption.**
- AES-256-GCM, 12-byte random nonce per encryption. The AES key is derived from the DEK
  (amended 2026-09-29, see Amendments).
- Associated data binds the ciphertext to its place:
  `raindeer/v1/{table}/{column}/{row_id}/{user_id}`. A ciphertext copied to another row, column
  or user fails to decrypt.
- Stored as `bytea`: 1 format-version byte, nonce, ciphertext with tag.
- Plaintext is the canonical JSON (UTF-8) of the domain value.
- Encryption and decryption happen in repositories through a `FieldCipher` bound to one user's
  DEK, obtained once per request or job. SQLAlchemy models see only bytes; domain models only
  plaintext. No SQLAlchemy `TypeDecorator`, because it would need the user's key implicitly.
- DEKs live in memory for one request or job, never in logs, never in `repr()`.
- Event payload hashes use an HMAC key derived from the DEK with HKDF
  (info `raindeer/event-hash/v1`), see ADR-0008.
- Plaintext columns, as in the plan: ids, user id, statuses, kinds, fact keys, benefit codes,
  dates and timestamps. They reveal which benefits and deadlines a user has; accepted so views
  can query them.

**Files (phase 3).** Stored objects must be decryptable only through the user's DEK (directly,
or with a per-file key wrapped by the DEK), so destroying the DEK covers files too.

**Account deletion (`delete_account`).** One transaction:
1. Delete every user-owned row, including all of the user's events.
2. Delete the `user_keys` row.
3. Keep the `users` row as a tombstone: `keycloak_sub` and preferences cleared, `deleted_at` set.
4. Insert one `delete_account` event for the tombstone, with no payload hash.

After commit, delete the user's stored files (phase 3); if that fails, they stay unreadable. A
later login with the same Keycloak account creates a new, empty user. The Keycloak account itself
is not deleted in the MVP; the user deletes it in Keycloak's account console (revisit in phase 8).

## Consequences

A database dump or leaked replica shows no case-file content without the master key. Queries
can't filter on encrypted values; views filter on plaintext columns and decrypt in the app.

**Known gap: backups.** The wrapped DEK lives in the same database as the data. A backup taken
before deletion still holds both, and the master key survives, so that backup can decrypt the
deleted user's data. Destroying the key only protects backups if one of these holds:
- wrapped DEKs live in a separate key store (KMS, Vault) with short or no backup retention; or
- a deletion log outside the backups is replayed after every restore.

Decide before staging (phase 9); until then only synthetic and the owner's own data exist.

## Alternatives considered

- Postgres `pgcrypto`: keys would pass through SQL and possibly into logs; no per-user wrapping.
- Transparent disk encryption only: does not protect dumps, replicas or backups; no per-user
  key destruction.
- One shared data key: simpler, but deletion could no longer destroy one user's data.
- Master key as a file (the plan's wording): equivalent in dev; the `.env` variable matches the
  owner checklist and keeps secrets in one place.

## Amendments

**2026-09-29 — field key derived from the DEK (owner-approved, task 1.2 review).** The DEK is
never used directly by a cipher or MAC; it only feeds HKDF-SHA256 (no salt, 32-byte output), with
one info label per purpose:
- field encryption: `raindeer/field/v1` (AES-256-GCM key of `FieldCipher`);
- event payload hashes: `raindeer/event-hash/v1` (unchanged).

Before this, the DEK was the AES-GCM key and also the HKDF input for the HMAC key: no known
practical attack, but one key in two primitives falls outside both primitives' security proofs.
Later uses (files in phase 3) get their own label. The stored byte format, the associated data and
the wrapping of the DEK are unchanged. Made before any data was stored, so no re-encryption.

**2026-09-29 — columns with personal values are encrypted even without † (owner-approved, task
1.3).** The plan's † list misses columns that hold amounts, dates or free text from the case
file. These are encrypted too:
- `findings.payload` (amounts; an `agent_proposal` holds the whole proposed command input) and
  `findings.title` (model-written text, like `body`);
- `deadlines.rule_inputs` (dates and amounts taken from decisions);
- `chat_messages.tool_calls` (tool arguments);
- `extractions.validation_errors` (messages may quote extracted values).

`findings.kind`, `findings.severity` and all object references stay plaintext, and so do
`decisions.legal_basis` and `decisions.appeal` (statute references and the authority's appeal
instructions, not the user's values). Rule for later tables: plaintext only for ids, statuses,
kinds and codes, dates and timestamps, references to other objects, and system metadata (rule ids,
versions, model aliases, MIME types, hashes, statute references, recurrence rules); anything
holding the user's values or free text is encrypted. A nullable encrypted column stores SQL
`NULL` for `None` (presence is not hidden).

**2026-10-01 — deletion and export details (owner-approved, task 1.10).**
- Deletion reads its tables from the metadata: every table with a `user_id` column. Case
  tables go first, rows that reference others before the rows they reference; then `events`,
  then `user_keys`. A new case table is deleted without being listed; a test fails while the
  export doesn't cover it.
- The tombstone's `origin_event_id` is NULL: the `register_user` event is gone, and the
  deletion event didn't create the user.
- Over HTTP, a retried `delete_account` that arrives after the first one committed carries the
  same token. The subject is cleared, so the request registers a new, empty user and the retry
  deletes that one: a second tombstone, no data. Accepted; the frontend signs out after
  deletion (phase 8).
- The export bundle leaves out the wrapped data key, the Keycloak subject, and the events'
  payload hashes and idempotency keys (integrity data, meaningless without the key). Schema
  version `1`.

**2026-10-12 — files (ADR-0015, accepted by the owner 2026-10-07; task 3.4).** Document files
take the first option under "Files (phase 3)": their key is derived from the DEK, and no per-file
key is stored.
- File encryption: AES-256-GCM over the whole file with the key from HKDF info `raindeer/file/v1`;
  associated data `raindeer/v1/file/{document_id}/{user_id}`; the field byte format (version
  byte, nonce, ciphertext with tag). A file moved to another document or user fails to decrypt,
  and so does a field ciphertext read as a file, or the reverse (other key, other associated data).
- File hash: `documents.sha256` holds the hex HMAC-SHA256 of the plaintext file, key from HKDF
  info `raindeer/file-hash/v1`, not a plain SHA-256.
- Object keys are `users/{user_id}/documents/{document_id}`: ids only, no file name or content
  type. Destroying the DEK makes every stored file unreadable; `delete_account` deletes the
  objects under `users/{user_id}/` after commit (task 3.10), and if that fails they stay
  unreadable.
