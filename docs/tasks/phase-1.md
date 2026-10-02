# Phase 1 — Domain core and command layer

Goal: the case file exists as typed domain objects and encrypted tables, every write goes through
the command framework, the API validates Keycloak tokens, views have typed query endpoints, and
a user can export or delete everything.
Spec: `docs/implementation-plan.md` → Data model v1, Command layer and API, Phase 1.
Decisions: ADR-0002, ADR-0005, ADR-0006, ADR-0008 (commands), ADR-0009 (encryption, deletion),
ADR-0010 (authentication), ADR-0011 (findings as kind + payload).

Phase done when:
- [ ] `tests/integration/test_phase1_flow.py` passes over HTTP with validated tokens: onboarding → agent-proposed fact → confirm and correct facts → create draft → fill fields → advance to answered. Every step writes exactly one event with the right actor
- [ ] A dump of every case-file table contains none of the seeded sentinel strings (test), confirmed once with `pg_dump` on the dev stack (recorded in 1.11 Notes)
- [ ] After `delete_account` the user's key row is gone, ciphertexts captured before deletion can't be decrypted, and only the tombstone user and its one deletion event remain
- [ ] Every phase 1 command has tests for permissions (another user's object → 404; agent calling a user-only command → 403) and idempotency (replay returns the stored result without a new event)
- [ ] All view endpoints appear with typed response models in the committed `backend/openapi.json`
- [ ] `just lint test` and CI green; mypy strict passes for `domain` and `commands`
- [x] ADR-0008, ADR-0009 and ADR-0010 accepted by the owner (2026-09-28)

Not in this phase (moved by the owner on 2026-09-28): `register_document`, `record_extraction` and
file storage → phase 3; `save_scenario`, `confirm_life_event` → phase 6; `generate_draft_text` →
phase 7. Their tables exist from 1.3; their endpoints return empty lists until then.

Order: 1.1 and 1.2 in parallel → 1.3 → 1.4 → 1.5 to 1.10 in parallel → 1.11.
Parallel tasks each add one line to `commands/__init__.py` and `api/` router includes; expect
trivial merge conflicts there.

---

## 1.1 Domain model and lifecycles
Status: done
Depends on: phase 0 done, owner: ADR-0008 accepted
Suggested model: opus high
Parallel: yes (with 1.2)

- Frozen Pydantic v2 models for every object in the concept's object model: User, Document, Extraction, Fact, Decision, Benefit, Deadline, Obligation, Finding, Scenario, Draft, Citation, Event, Notification, ChatMessage, with shared fields (`id`, `user_id`, `status`, `created_at`, `updated_at`, `origin_event_id`).
- Value types: `Money` (integer cents, EUR only), `DatePeriod`, a typed `FactValue` union; UUIDv7 ids from a small generator in `domain/ids.py` (Python 3.12's stdlib has none; no new dependency).
- Status enums and transition tables as pure functions for documents, facts, deadlines, findings, drafts and scenarios. Drafts: drafting ⇄ ready → submitted → awaiting → answered.
- Fact key registry v1 (`domain/fact_keys.py`) for the unemployed-renter persona (household, housing and rent, income, main situation, current benefits, large expenses): key, value type, unit. Provenance kinds: document, calculated, estimated, user, unknown.
- Finding kinds with typed payloads, including `agent_proposal` (ADR-0008). Findings are rendered from kind + payload via i18n; `title`/`body` hold model-written text only (ADR-0011). Draft type codes for the six v1 draft types (enum only; field specs arrive with the catalog in phase 7).

Files: `backend/src/raindeer/domain/**`, `backend/tests/domain/**`

Done when:
- [x] Every object in the object model has a domain model; every status named in the plan's data model is in an enum
- [x] Transition tests cover every (from, to) pair for facts, deadlines, findings and drafts (Hypothesis or exhaustive table)
- [x] UUIDv7 tests: version and variant bits per RFC 9562, ids sort by creation time
- [x] A test fails if any module in `domain/` imports from `db`, `api`, `commands`, `worker` or an I/O library
- [x] `uv run mypy src/raindeer/domain` passes in strict mode
- [x] Fact key registry added under "Needs owner review" in `STATUS.md`

Notes:
- Evidence: `test_every_concept_object_has_a_model`, `test_plan_statuses_are_in_enums` (a); `test_every_pair` over the full status product (b); `test_domain_ids.py` (c); `test_domain_purity.py` (d); `uv run mypy --strict src/raindeer/domain` clean (e); STATUS.md "Needs owner review" (f). `just lint test`: 271 backend tests passed.
- Modules: `base` (frozen, `extra="forbid"`, aware datetimes, `updated_at >= created_at`), `ids`, `values`, `statuses`, `lifecycles`, `fact_keys`, `findings`, `drafts`, `kinds`, `refs`, `actors`, `models`. Tests in `backend/tests/domain/test_domain_*.py` (prefix because `tests/` has no `__init__.py`).
- Transitions are exhaustive tables, not Hypothesis (not a dependency); documents and scenarios are covered too. Choices where the plan is silent: fact confirmed → superseded only (by `correct_fact`); deadline tracked → dismissed allowed; document failed → parsing (retry); drafts move one step at a time. Listed under "Needs owner review".
- Statuses the plan doesn't name: user `active`/`deleted`, extraction `recorded`, decision `active`/`superseded`, obligation `active`/`ended`, citation `unverified`/`verified`/`rejected` (the plan's `verified` column becomes a property), notification `scheduled`/`sent`/`cancelled` (`sent_at` set exactly when sent), chat message `complete`/`failed`. Benefit statuses from the concept.
- `Event` has no `status`, `updated_at` or `origin_event_id`; `payload_hash` is 32 bytes or None (tombstone event only). `User` has no `user_id`; its `origin_event_id` is nullable because `delete_account` deletes the `register_user` event (1.3 needs `ON DELETE SET NULL` or a nullable FK there).
- UUIDv7 uses RFC 9562 §6.2 method 2 (increment the 74 random bits within a millisecond, borrow the next millisecond on overflow); clock and randomness are injectable.
- Purity is checked twice: an AST allowlist of imports per module, and a fresh interpreter that imports all of `domain` and asserts no db/api/commands/worker/config/sqlalchemy/psycopg/httpx/fastapi/procrastinate/structlog module got loaded.
- Onboarding answers use provenance `user`; the plan's "source 'onboarding'" is not a separate kind (1.6 can revisit).
- `Money` is signed (recoveries, deductions); fact values reject negative amounts and counts. `FactValue` is a union tagged by `type`, so bool/int and str/date can't be confused.
- Extra enums in `kinds.py` (document types, authorities, delivery methods, deadline and obligation kinds, channels) are first guesses for phases 3–4 to extend.
- Review (reviewer agent): blocker fixed. `model_copy(update=...)` skips validation, so commands must use `DomainModel.evolve(**changes)`, which re-validates (test). Should-fix items fixed: `Event` writes `payload_hash` as base64 in JSON (round-trip test); the User tombstone clears `locale` and `plain_language` as well (ADR-0009 "preferences cleared"), so both are None exactly when deleted; UUIDv7 rejects timestamps outside 48 bits. Nits fixed: stale-pair check in the lifecycle test, fork caveat on `new_id`, `DeadlineFoundPayload.due_date` documented as a snapshot, `dict` payload fields documented as read-only.
- For 1.3: `users.locale`, `users.plain_language`, `users.keycloak_sub` and `users.origin_event_id` are nullable (tombstone). Facts are checked against the registry on every load, so renaming or removing a key or narrowing a code list needs a data migration.
- For 1.4: `ResultRef.status` is a plain `str`; a union of the status enums would give `CommandResult` a typed OpenAPI schema.

## 1.2 Envelope encryption
Status: done
Depends on: 0.5, owner: ADR-0009 accepted
Suggested model: opus high
Parallel: yes (with 1.1)

- `KeyProvider` protocol and `EnvKeyProvider` reading `RAINDEER_MASTER_KEY` (base64, 32 bytes) through the settings from 0.5; entry in `infra/compose/.env.example` without a value.
- DEK generation, wrap and unwrap with key version; `FieldCipher` bound to one user's DEK with the associated data and byte format from ADR-0009.
- HMAC helper for event payload hashes, keyed via HKDF from the DEK.
- Only the `cryptography` package; no other dependency.

Files: `backend/src/raindeer/security/keys.py`, `backend/src/raindeer/security/crypto.py`, `backend/src/raindeer/config.py`, `infra/compose/.env.example`, `backend/tests/security/**`

Done when:
- [x] Round-trip tests pass; tampered ciphertext, another row's/column's/user's associated data, and the wrong DEK each raise
- [x] Missing or wrong-length master key fails at startup with an error that doesn't contain the value
- [x] `repr()` and `str()` of key, provider and cipher objects contain no key material (test)
- [x] HMAC of the same input differs between two users' keys (test)

Notes:
- Evidence: (a) `test_round_trip`, `test_wrap_unwrap_round_trip`, `test_every_tampered_byte_raises` (every byte flipped), `test_another_{row,column,table}_raises`, `test_another_users_associated_data_raises` (same DEK, only the user id differs), `test_wrong_data_key_raises`, `test_unwrap_{for_another_user,under_another_master_key,of_tampered_or_truncated_key}_raises`; (b) `test_api_refuses_to_start_without_master_key`, `test_wrong_master_key_fails_without_echoing_it`, `test_wrong_master_key_from_the_environment_fails_without_echoing_it`, plus by hand: `just api` with the owner's `.env` started and `/health` answered 200; uvicorn without the key stopped with `MasterKeyMissingError`, with a 24-character key with a `ValidationError` whose output doesn't contain the value; (c) `test_repr_and_str_contain_no_key_material` (hex, base64, bytes repr, int list), `test_cipher_repr_and_str_contain_no_key_material`; (d) `test_payload_hash_differs_between_users_keys`. `just lint test`: 325 backend tests passed; `mypy --strict` on `security` and `config.py` clean.
- Owner-approved deviations from ADR-0009's wording: `wrap(dek, user_id)` and `unwrap(wrapped, key_version, user_id)` take the user id (needed for the associated data), wrap AD `raindeer/v1/user_keys/{user_id}`, wrapped DEK is nonce ‖ ciphertext+tag with no format byte (`key_version` plays that role, 60 bytes). `master_key` is optional in `Settings` so Alembic, the worker and CI run without it; it is validated whenever set, and an empty value counts as unset. `create_app` builds `EnvKeyProvider.from_settings()` eagerly (`app.state.key_provider`), so the API refuses to start without it.
- `raindeer.security.*` joined the mypy strict overrides (owner's OK). `cryptography` 50.0.1 pulls in `cffi` and `pycparser`.
- Table and column names in the associated data must match `[a-z_][a-z0-9_]*` (no `/`, so the AD parses one way only); `row_id` and `user_id` must be `UUID` objects (a `str` id in another spelling would encrypt and then never decrypt).
- `DataKey` refuses pickle and copy (the review found `pickle.dumps` wrote the raw key); equality is constant-time; unhashable.
- `test_security_config.py` removes `RAINDEER_MASTER_KEY` from the environment: `just test` passes `.env` through.
- Review (reviewer agent): no blockers. Should-fix fixed (pickle leak). Nits fixed: UUID guard, Protocol test renamed to a real round trip, environment-path test. Resolved after the review: the DEK was both the AES-GCM field key and the HKDF input for the HMAC key. The owner approved deriving the field key too (HKDF-SHA256, info `raindeer/field/v1`), recorded as a dated amendment of ADR-0009; test `test_field_key_is_derived_not_the_data_key_itself`, 326 tests. The stored byte format and associated data are unchanged. Not done: a per-request hasher (HKDF runs per call), shared nonce/tag constants.
- For 1.3: repositories serialise domain values to canonical JSON (UTF-8) and call `FieldCipher.encrypt/decrypt(table, column, row_id, bytes)` with the real table and column names; `user_keys.wrapped_dek` is 60 bytes, `key_version` 1.
- For 1.4: `event_payload_hash(dek, canonical_payload)` gives the 32-byte `Event.payload_hash`; commands need the `DataKey` and the `FieldCipher` for the request. The key provider is on `app.state.key_provider`.
- Worker: no key provider yet; add the same startup check when jobs touch the case file (phase 3).

## 1.3 Case-file schema and first migration
Status: done
Depends on: 1.1, 1.2
Suggested model: sonnet high

- SQLAlchemy 2 models for every case-file table in the plan's data model plus `user_keys`; † columns as `bytea`, the rest plaintext as in ADR-0009; `timestamptz` for timestamps, `date` for dates.
- `events` as in ADR-0008: unique `(user_id, command, idempotency_key)`, trigger rejecting `UPDATE`, `origin_event_id` foreign keys `DEFERRABLE INITIALLY DEFERRED`.
- `citations.section_version_id` without a foreign key; corpus tables arrive in phase 5 (note it there).
- Repositories per aggregate: every query filtered by `user_id`, encryption through `FieldCipher`, domain models in and out. Tests may seed rows through repositories; routers, tasks and agents may not.
- Alembic migration for the case file on top of the phase 0 baseline; test database setup (separate database, migrated once per test session).

Files: `backend/src/raindeer/db/models/**`, `backend/src/raindeer/db/repositories/**`, `backend/src/raindeer/db/migrations/versions/*`, `backend/tests/db/**`, `backend/tests/conftest.py`

Done when:
- [x] `just migrate` applies on a fresh database and downgrading to the baseline succeeds
- [x] Repository round-trip test per table: domain object in, equal object out
- [x] A test reading raw rows with SQL finds only ciphertext in every † column
- [x] A test shows user A's repository calls never return user B's rows
- [x] `UPDATE` on `events` raises

Notes:
- Evidence: (a) `just migrate` on the dev database applied 0001 → 0002 and a second run was a no-op; a throwaway `raindeer_migratecheck` (created and dropped as the Postgres superuser; the `raindeer` role has no CREATEDB) migrated from empty to head, downgraded to 0001 (only Procrastinate tables and `alembic_version` left) and upgraded again; in the suite, `test_downgrade_to_the_baseline_and_upgrade_again` and `test_migration_matches_the_models` (autogenerate diff with type comparison is empty); CI migrates a fresh database twice. (b) `test_round_trip` and `test_update_round_trip` for all 13 case tables, guarded by `test_every_case_table_has_a_repository_and_a_sample`; user, tombstone, `user_keys` and event round trips. (c) `test_bytea_columns_are_exactly_the_encrypted_ones`, `test_raw_rows_hold_only_ciphertext` (format byte, length, and decryption with the real table, column and row id gives the canonical JSON), `test_no_sentinel_in_any_raw_row` (`row_to_json` of every row of the user), `test_ciphertext_moved_to_another_row_does_not_decrypt`. (d) `test_case_repositories_are_scoped_to_one_user` (get, get_for_update, list, relabelled update, per table), `test_event_repository_is_scoped_to_one_user`. (e) `test_update_on_events_raises`, `..._even_without_matching_rows`. `just lint test`: 391 backend tests passed. Mutation checks by hand, each made the matching test fail: a sentinel in a plaintext column, the user filter removed, the trigger dropped, a dangling `origin_event_id`.
- Encrypted columns: the plan's † list plus `findings.payload`/`title`, `deadlines.rule_inputs`, `chat_messages.tool_calls`, `extractions.validation_errors` (owner-approved, ADR-0009 amendment of 2026-09-29, with a rule for later tables). A nullable encrypted column stores `NULL` for `None`.
- Schema: `db/models/{base,users,events,case_file}.py`. Statuses and kinds are `text` without CHECK constraints (domain models validate every loaded row; kinds will grow). Object references to several tables are `<name>_type` + `<name>_id` without a foreign key; periods `<name>_start`/`<name>_end`; plaintext lists and appeal instructions `jsonb`. References to one table are composite `(user_id, x)` foreign keys, so rows can only point at their own user's documents, decisions and events; `origin_event_id` ones are `DEFERRABLE INITIALLY DEFERRED`. `users.origin_event_id` → `events.id` is nullable, `ON DELETE SET NULL`, added after both tables exist. Indexes: `(user_id, status)` on every case table, plus facts by key, deadlines by due date, citations by owner, chat messages by thread.
- Events trigger is `BEFORE UPDATE … FOR EACH STATEMENT`, so even an UPDATE matching no rows fails; DELETE stays allowed for `delete_account`.
- Repositories (`db/repositories`) use Core statements on the tables, not ORM objects (no stale identity map). A case repository is built from `(session, cipher)` and takes the user id from the cipher; `add` refuses another user's object, `update` never rewrites `id`, `user_id` or `created_at` and raises `NotFoundError` when this user has no such row. `UserRepository` and `UserKeyRepository` take only the session, `EventRepository` a user id (the tombstone's event is written after the key is gone). `db/codec.canonical_json` is the plaintext format; 1.4 can use it for payload hashes.
- Test database: `tests/conftest.py` migrates `RAINDEER_TEST_DATABASE_URL` once per session (through `config.attributes["database_url"]`, which `env.py` now accepts; this fixes the 0.5 nit) and refuses a database whose name doesn't end in `_test`, because the downgrade test drops the case tables. Each test runs in an outer transaction that is rolled back; the session fixture runs `SET CONSTRAINTS ALL IMMEDIATE` at teardown, so deferred foreign keys are checked even though nothing commits. Tests that expect a database error wrap it in `begin_nested()`. Sample objects and seeding: `tests/db/case_samples.py`.
- Review (reviewer agent): no blockers. Should-fix items fixed: associated data checked against the real names (decrypt in the raw-row test, moved-ciphertext test); `_test` guard; deferred foreign keys checked at teardown (found a dangling `origin_event_id` in a user test); phase 5 note added to the implementation plan. Nits fixed: `update` keeps id/owner/created_at; `db.models` imports Alembic only for type checking.
- For 1.4: repositories never commit. `EventRepository.get_by_idempotency_key(command, key)` is the replay lookup. `ResultRef` → `events.result` is `jsonb`.
- For 1.10: `users.origin_event_id` can point at another user's event (a composite key would need `ON DELETE SET NULL (origin_event_id)`, Postgres 15+); deleting events checks every case table's deferred foreign key without an index on `(user_id, origin_event_id)`, fine at MVP scale. `delete_account` must delete case rows before their documents and decisions (those foreign keys aren't deferred).
- For phase 5: `citations.section_version_id` has no foreign key yet (noted in the implementation plan's phase 5).

## 1.4 Command framework, command endpoint and first commands
Status: done
Depends on: 1.3, owner: ADR-0008 accepted
Suggested model: opus high

- Registry, `@command` decorator, `CommandContext` and dispatcher as in ADR-0008: validate → authorise → idempotency → handler → event → commit → after-commit effects.
- Propose helper and agent policy checks, tested with a fake agent actor.
- `POST /v1/commands/{name}`: `Idempotency-Key` header required, system-only commands not routable, errors mapped to HTTP as in ADR-0008. The current user comes from a dependency that is a test principal in this task; 1.5 replaces it.
- `register_user` (system: user row plus wrapped DEK, idempotent per `keycloak_sub`) and `update_preferences` (user: locale fi/sv/en, plain language on/off).

Files: `backend/src/raindeer/commands/_framework/**`, `backend/src/raindeer/commands/register_user.py`, `backend/src/raindeer/commands/update_preferences.py`, `backend/src/raindeer/api/commands.py`, `backend/tests/commands/**`

Done when:
- [x] Each command writes exactly one event with the right actor kind; a failing handler rolls back both its rows and the event
- [x] Replay with the same key and body returns the stored result with `replayed: true` and no new event; same key with a different body → 409; two concurrent identical requests produce one event
- [x] Agent actor on a user-only command → 403; system-only command over HTTP → 404
- [x] Event `payload_hash` is the HMAC from 1.2 (test)
- [x] `uv run mypy src/raindeer/commands` passes in strict mode

Notes:
- Evidence: (a) `test_one_event_with_the_callers_actor` (user, agent, system on a fake command), `test_writes_one_system_event_for_the_new_user`, `test_writes_one_user_event`; `test_failing_handler_rolls_back_rows_and_event` (created finding, user update, event and after-commit effect all gone). (b) `test_replay_returns_the_stored_result_without_a_new_event`, `test_same_key_with_another_body_conflicts`, HTTP `test_replay_and_conflict`; `test_commands_concurrency.py` commits for real with a barrier after the idempotency lookup, for a fake command, `update_preferences` and `register_user` (one event, one replayed result; the log shows each took the retry path). (c) `test_agent_on_a_user_only_command_is_refused` (`ActorNotPermittedError`, mapped to 403 in `test_error_statuses_follow_the_adr`), `test_system_only_and_unknown_commands_are_not_routes`. (d) `test_payload_hash_is_the_hmac_of_the_canonical_input` recomputes it with `event_payload_hash`. (e) `uv run mypy src/raindeer/commands`: no issues in 9 files. `just lint test`: 498 backend tests passed. Mutation checks by hand: disabling the retry failed the three concurrency tests; skipping the hash comparison failed both conflict tests. Scratch smoke run of the real app (lifespan, test database, real commits): 401 without principal, then 200, replay, 409, one event per command.
- Owner decisions (2026-09-29): one typed route per user command under `/v1/commands/<name>` instead of one generic `{name}` route, so OpenAPI has each input schema; nested dispatch built now for 1.7. Owner approved (2026-09-30) that a replay from another actor kind is a 409. All recorded as ADR-0008 amendments, with the other implementation details (handler returns refs, event id taken before the handler, retry on any unique violation, `register_user` idempotent per subject, default proposal path, nested key `uuid5(parent_key, name)`).
- Framework layout: `commands/_framework/{registry,context,dispatch,propose,errors}.py`. `CommandSpec` validates the policy at registration (agent mode `forbidden` exactly when agents aren't allowed; `handles_proposals` only with `propose`; `existing_user` only on system-only commands; input frozen with `extra="forbid"`). `Registry` is a class so tests use a private registry of fake commands; the app uses `registry`, filled by importing `raindeer.commands`. `CommandServices(session_factory, key_provider, clock, registry)` is built in the API lifespan (`app.state.command_services`).
- Dispatcher: one session and transaction per call; any `UniqueViolation` rolls back and retries once, and the retry replays or re-raises. `NotFoundError` → `ObjectNotFoundError` (404), `InvalidTransition` → `TransitionNotAllowedError` (409). Invalid input errors and 422 bodies keep only `loc` and `type`. Logs carry command name, actor kind, event id and `replayed` only. After-commit effects run after the commit; a failing effect is logged, not raised.
- Propose: an agent on a `propose` command gets an `agent_proposal` finding (severity `info`, command name and input) and the handler doesn't run. A command that creates `proposed` objects sets `handles_proposals=True`, checks `ctx.proposing` and calls `record_proposal(ctx, command, input, related=...)`; the dispatcher fails a proposing run that recorded no proposal.
- Outside the file list: `db/engine.py` sets `hide_parameters=True` (review finding: `IntegrityError` text quoted statement parameters such as the wrapped DEK and the subject into logged tracebacks), with `tests/db/test_db_engine.py`; `api/deps.py` (`Principal`, `get_principal`, `get_command_services`); `api/app.py` adds the router and a global `RequestValidationError` handler.
- Review (reviewer agent): no blockers. Fixed: `hide_parameters`; error status looked up along the MRO, with statuses pinned to ADR-0008's table; concurrency-test cleanup by subject; ADR amendment; nested-key docstring. The actor-kind replay rule came after the review (owner-approved, test first).
- For 1.5: replace `get_principal` in `api/deps.py`; provision with `dispatch(services, "register_user", {"keycloak_sub": sub}, actor=Actor.system(...), user_id=None, idempotency_key=new_id())`: any key works, a known subject replays and a race resolves on `uq_users_keycloak_sub`. Defaults are locale `fi`, plain language off.
- For 1.6–1.10: add the command module's import to `commands/__init__.py` and a line to `EXPECTED_POLICIES` in `tests/commands/test_commands_registry.py`; routes appear on their own. Fake commands and helpers: `tests/commands/command_support.py`; the `services` fixture runs dispatches in savepoints of the test transaction, `committed` really commits. Handlers set `origin_event_id=ctx.event_id` and timestamps from `ctx.now`; "today" is `ctx.today` (Helsinki).
- For 1.7: `accept_finding` calls `ctx.dispatch_nested(payload.command, payload.input)`: runs as the user, same transaction and correlation id, own event; one parent can dispatch a given command only once (derived key).
- For 1.9: `ResultRef.status` is still a plain `str`.
- For 1.10: `export_case_file` returns its bundle in the response, not the event; `CommandResult` has no field for that yet.

## 1.5 Keycloak token validation and user provisioning
Status: done
Depends on: 1.4, 0.3
Suggested model: opus high
Parallel: yes (with 1.6–1.10)

- Add PyJWT with the `crypto` extra (approved 2026-09-28, ADR-0010). `security/auth.py` validates bearer tokens as in ADR-0010.
- Realm update: `raindeer-api` audience mapper, dev-only client with direct access grants; confirm the web client is confidential and two fictional test users exist (from 0.3).
- Current-user dependency: validate → find user by `sub` → `register_user` on first sight (race-safe) → principal. Replaces the test principal from 1.4.
- `just token <user>` fetches a dev token for manual API calls.

Files: `backend/src/raindeer/security/auth.py`, `backend/src/raindeer/api/deps.py`, `infra/keycloak/realm-raindeer.json`, `justfile`, `backend/tests/security/test_auth.py`

Done when:
- [x] Unit tests with a locally generated RSA key: a valid token gives a principal; expired, wrong issuer, wrong audience, unknown `kid`, `alg: none` and HS256-signed tokens → 401
- [x] Two concurrent first requests for a new `sub` create exactly one user and one key
- [x] Integration test marked `keycloak` (run with the stack up): a dev-client token for the test user is accepted by the API
- [x] Captured log output of the auth tests contains no token or claim values

Notes:
- Realm re-import (2026-09-30): the owner deleted the `raindeer` realm (approved plan; the agent's own delete was blocked by the permission layer) and restarted Keycloak, which imported the file. Before the delete the live realm held only the file's content plus Keycloak's built-in clients (users `aino.testi`, `eero.testi`, no identity providers). Checked afterwards via the admin API: `raindeer-web` confidential and `raindeer-dev` public with direct grants, each with the `raindeer-api` audience mapper (access token yes, ID token no); both test users present. (c) `test_a_dev_keycloak_token_is_accepted` passes: a `raindeer-dev` password-grant token for `aino.testi` is accepted over HTTP (`register_user` then `update_preferences`), and the ID token from the same response is refused with 401. `just token aino.testi` prints a token with `aud: raindeer-api`, `azp: raindeer-dev` and a 300 s lifetime (claims checked, token not printed). Test users' `sub` values changed with the re-import.
- Evidence: (a) `tests/security/test_auth.py` runs PyJWT's real JWKS client against a local stub JWKS HTTP server (`tests/auth_support.py`): valid token; `test_claims_are_checked` (issuer, audience, missing claims), `test_times_beyond_the_leeway_are_rejected` / `_within_the_leeway_are_accepted` (±35 s out, ±25 s in), `test_unknown_kids_dont_refetch_during_the_cooldown`, `test_alg_none_is_rejected_without_fetching_keys`, `test_hs256_signed_with_the_public_key_is_rejected`; over HTTP `test_an_invalid_token_is_401`. (b) `tests/commands/test_commands_auth.py::test_concurrent_first_requests_create_one_user_and_one_key`: real commits, a barrier in `register_user`'s lookup, one user, one `user_keys` row, one `register_user` event. (d) `test_auth_logs_hold_no_token_or_claim_values`: 7 rejections plus one success, stdout, stderr and caplog; exactly 7 `token_rejected` lines; no token, token segment, sub or aud/iss/kid sentinel. Mutation checks by hand: logging the token, leeway 0, no `alg` header check, chaining PyJWT's exception, no fetch pause and no signing-key check each failed at least one test. `just lint test` green: 557 backend tests with the stack up, including the `keycloak` test.
- Implementation: `security/auth.py` `TokenValidator` (header `alg`/`kid` checked before any key lookup; `jwt.decode` with RS256 only, `require` exp/iss/aud/sub, 30 s leeway; non-empty `sub`); `_RealmKeys` subclasses `PyJWKClient` to pause fetching 5 s after a failure. PyJWT 2.15 already limits unknown-`kid` refetches (`cooldown_duration`, 30 s), so there is no own limiter. 401 `invalid_token` / `not_authenticated`, 503 `auth_unavailable`; details in the ADR-0010 amendment (owner-approved 503). `get_principal` validates in a worker thread, looks up by `keycloak_sub`, else dispatches `register_user` as `Actor.system("first_sign_in")` with a fresh key.
- Settings: `RAINDEER_OIDC_ISSUER` (required by the API, no trailing slash), `RAINDEER_OIDC_AUDIENCE` (default `raindeer-api`), optional `RAINDEER_OIDC_JWKS_URL` for containers (parked item from 0.5). Not verified: fetching keys via `http://keycloak:8080` from a container.
- Realm: audience mapper per client (access token only), not a realm client scope: a realm import that defines `clientScopes` drops Keycloak's built-in scopes. `raindeer-dev` is public with direct access grants only. `just token <user>` runs `infra/keycloak/dev_token.py` through `uv run --env-file`; only the token goes to stdout.
- Outside the file list: `config.py`, `api/app.py`, `tests/auth_support.py`, `tests/commands/test_commands_auth.py` (HTTP tests need the command fixtures), `oidc_issuer` added to the app-building tests (`test_health.py`, `test_security_config.py`, `test_commands_api.py`), `.env.example`, ADR-0010 amendment, `pyproject.toml` (`pyjwt[crypto]` 2.15.1, `keycloak` marker).
- Review (reviewer agent): no blockers. Fixed: non-JSON and non-signing key sets gave 500/401 instead of 503; no fast failure while Keycloak is down; token times computed at collection in two tests; trailing-slash issuer; 503 log line now carries a reason.
- For 1.10: `get_principal` doesn't check the user's status; it relies on `delete_account` clearing `keycloak_sub` (the tombstone), so a deleted user's next sign-in creates a new, empty account.

## 1.6 Onboarding and fact commands
Status: done
Depends on: 1.4
Suggested model: sonnet high
Parallel: yes (with 1.5, 1.7–1.10)

- `docs/catalog/onboarding.yaml`: the questions for household, housing and rent, main situation, current benefits and recent large expenses, each mapped to fact keys from 1.1. Served through `/v1/catalog` (1.9).
- `answer_onboarding`: user → confirmed facts with source `onboarding`; agent → proposed facts plus an `agent_proposal` finding; answering again supersedes the earlier fact.
- `confirm_fact`, `correct_fact` (old fact superseded with `valid_to` set, new confirmed fact with source `user`), `dismiss_fact`; user only.
- Recomputation registered as an after-commit effect that does nothing yet (phase 6).

Files: `docs/catalog/onboarding.yaml`, `backend/src/raindeer/commands/{answer_onboarding,confirm_fact,correct_fact,dismiss_fact}.py`, `backend/tests/commands/**`

Done when:
- [x] Table-driven tests per command: success, invalid transition → 409, another user's fact → 404, agent actor handled per its policy
- [x] Correcting a fact leaves the old one superseded and the new one pointing to it
- [x] An answer whose value doesn't match the fact key's type → 422
- [x] Onboarding spec added under "Needs owner review" in `STATUS.md`

Notes:
- Evidence: (a) `tests/commands/test_commands_fact_review.py`: `TRANSITIONS` lists every (command, status) pair for `confirm_fact`, `correct_fact` and `dismiss_fact` (`test_the_table_covers_every_status_for_every_command`, `test_transitions`: refused pairs raise `TransitionNotAllowedError`, leave the fact unchanged and write no event), `test_another_users_fact_is_not_found`, `test_only_the_user_resolves_facts` (agent and system → `ActorNotPermittedError`), one user event and replay per command; over HTTP `test_fact_errors_over_http` (409 `invalid_transition`, 404 `not_found`). `test_commands_answer_onboarding.py`: user path, agent path (`test_agent_answers_become_proposed_facts_with_a_finding_each`), system refused, replay, invalid input table. (b) `test_correcting_supersedes_the_fact_and_adds_the_users_value` (old: superseded, `valid_to` set; new: confirmed, source `user`, `supersedes_id` = old id), `test_correcting_a_proposed_fact_also_replaces_the_confirmed_one`. (c) `test_answer_of_the_wrong_type_is_422_without_the_value` and `test_correction_of_the_wrong_type_is_422` over HTTP; `test_invalid_input`, `test_correction_must_fit_the_facts_key` in-process. (d) STATUS.md. `just lint test` green: 677 backend tests, mypy clean on 71 files. Mutation checks by hand (17, one at a time, each failed a test): no user lock, `valid_to` not set or taken from the UTC date, proposal filter removed, confirm without superseding, no value check, no back-pointer, and others.
- Owner decisions (2026-09-30): onboarding facts keep provenance `user` (no `onboarding` kind; 1.10 tells them apart by the origin event's command); new column `facts.supersedes_id`; `valid_to` on supersede; fact commands close the agent's proposals themselves; PyYAML declared in `pyproject.toml`. The proposal rules are an ADR-0008 amendment.
- Outside the file list: `Fact.supersedes_id` (a fact can't supersede itself); migration `0003_fact_supersedes.py` (column, `uq_facts_user_id_id`, composite foreign key to the same user's fact, not deferred); `FactRepository.list_open_for_update(key)` and `FindingRepository.list_new_about_for_update(ref)` (JSONB containment on `related_objects`); shared code in `commands/_facts.py`; test helpers `read_facts`, `seed_fact`, `seed_proposal` and the `recomputations` fixture; `committed` cleanup deletes facts; the OpenAPI route test now compares with the registry; `docs/catalog/README.md` and the plan's `facts` row.
- Migration 0003: checked by the suite on the test database (upgrade, downgrade to 0001 and back, autogenerate diff empty). The owner ran `just migrate` on the dev database after the session (2026-09-30); the agent did not check the result.
- Behaviour: a key has at most one confirmed fact. User `answer_onboarding` supersedes the key's confirmed and proposed facts and adds a confirmed one whose `supersedes_id` is the previous confirmed fact (none if there were only proposals). `confirm_fact` supersedes the key's confirmed fact and points to it; other proposals for the key stay open. `correct_fact` works on proposed and confirmed facts, points to the corrected fact, keeps its `valid_from`, and also supersedes the key's other confirmed fact. `dismiss_fact` only changes the status. Order of checks in `correct_fact`: 404, then 422, then 409.
- `valid_to` of a superseded fact: today in Helsinki; an earlier `valid_to` stays; a fact that hadn't started ends on its `valid_from` (`test_end_of_a_superseded_fact`, `test_superseded_facts_end_on_the_helsinki_date`).
- Agent path: one proposed fact plus one `agent_proposal` finding per answer (follow-up `confirm_fact {fact_id}`, the fact as related object); nothing believed changes, so no lock and no recomputation. Only proposals whose command is `confirm_fact` for that fact are closed (accepted on confirm, dismissed on correct, dismiss or supersede).
- Concurrency: every user-path fact command locks the user row (`UserRepository.get_for_update`, now `FOR NO KEY UPDATE`, so inserts that reference the user neither wait nor block) before it reads facts; `test_concurrent_answers_leave_one_confirmed_fact` commits for real and fails without the lock. `ctx.now` is taken before the lock, so rows written by a later-started command can be newer: `_facts.touched_at` keeps `updated_at` from moving backwards.
- Input: `answer_onboarding` takes 1 to 15 answers `{key, value}` with unique keys; any registered key is accepted, and `required`/`show_if` from the spec are not enforced. The empty list is refused in a model validator, not by `min_length`: Pydantic counts only a tuple's valid items, so one bad answer was reported twice.
- Recomputation: `_facts.recompute_benefits(user_id)` has an empty body by design; the four commands register it after commit on the user path.
- Review (reviewer agent): one blocker, fixed. A command that changed a row written by a later-started command failed the `updated_at >= created_at` check with an unmapped error (500); fixed with `touched_at`, tests `test_answer_that_started_before_the_earlier_fact_was_written` and `test_a_command_that_started_before_its_rows_were_written_still_applies`. Also fixed: user lock weakened to `FOR NO KEY UPDATE`; a handler's `InvalidInputError` now gives the same 422 body as request validation (`api/commands.py`, `loc` prefixed with `body`); test for the pointer `confirm_fact` keeps; the plan's `answer_onboarding` row; owner-review items extended. Left as is: `dismiss_fact` requests recomputation (the plan says it does). Not verified by the reviewer or me: the 1.7 deadlock below (reasoned from lock order), and the timestamp fix under a live race with the system clock (reproduced by setting the clock back).
- For 1.7: `accept_finding` and `dismiss_finding` must lock the user row (`_facts.lock_facts`) before they read the finding. Fact commands lock user → fact → finding; a finding command that locks the finding first and then dispatches `confirm_fact` can deadlock with them. `accept_finding` should mark the finding accepted before it dispatches `confirm_fact`; then the nested command finds no open proposal and the finding appears once, in the parent's result. `dismiss_finding` on a fact proposal leaves the fact proposed (decide whether it should dismiss the fact too).
- For 1.7 and 1.8: every command that updates an existing row has the same timestamp trap; use `max(ctx.now, row.updated_at)` (move `touched_at` into the framework if more commands need it).
- For 1.9: load the spec with `yaml.safe_load`; mypy needs `types-PyYAML` once `src` imports `yaml` (tests aren't type-checked). Types, units and codes come from the registry, not the YAML. `/v1/file` can show `supersedes_id` and should render proposed facts differently from confirmed ones (an agent's proposal also carries provenance `user`). `text_en`/`help_en` are review texts, not UI text.
- For 1.10: provenance of a fact = origin event (command `answer_onboarding`, `correct_fact`, later `record_extraction`; actor) plus the `supersedes_id` chain. `delete_account` must delete a user's facts in one statement (self-reference, checked per statement; no index on `(user_id, supersedes_id)`, fine at MVP scale). It should lock the user row, and `lock_case_file` (`commands/_case.py`; `lock_facts` until 1.7) should then refuse a user that is no longer active, so a fact command that loaded the key just before the deletion can't write afterwards.

## 1.7 Deadline and finding commands
Status: done
Depends on: 1.4
Suggested model: sonnet medium
Parallel: yes (with 1.5, 1.6, 1.8–1.10)

- `track_deadline`, `dismiss_deadline` (user; agent → proposal finding), `complete_deadline` (user only; added in ADR-0008).
- `accept_finding`, `dismiss_finding` (user only). Accepting an `agent_proposal` finding dispatches its follow-up command as the user in the same transaction (own event, same correlation id).
- Tests seed proposed deadlines and findings through repositories; the system commands that create them come in phases 3 and 4.

Files: `backend/src/raindeer/commands/{track_deadline,dismiss_deadline,complete_deadline,accept_finding,dismiss_finding}.py`, `backend/tests/commands/**`

Done when:
- [x] Table-driven tests per command: success, invalid transition → 409, another user's object → 404, agent actor handled per its policy
- [x] Accepting the finding for an agent-proposed fact confirms the fact and writes two events with the same correlation id
- [x] `complete_deadline` on a proposed or dismissed deadline → 409

Notes:
- Evidence: (a) `tests/commands/test_commands_deadlines.py` and `test_commands_findings.py`: `TRANSITIONS` lists every (command, status) pair (`test_the_table_covers_every_status_for_every_command`, `test_transitions`: refused pairs raise `TransitionNotAllowedError`, leave the row unchanged and write no event), `test_another_users_deadline_is_not_found` / `..._finding_is_not_found`, unknown ids, `test_system_actor_is_refused`, `test_an_agent_may_not_complete_a_deadline`, `test_only_the_user_clears_the_inbox` (`ActorNotPermittedError`), `test_an_agents_call_becomes_a_proposal`, `test_an_agent_cannot_propose_what_the_user_could_not_do`, `test_an_agent_cannot_propose_for_another_users_deadline`; one user event and replay per command, replay of an agent's call. Over HTTP: `test_another_users_finding_is_404`. (b) `test_accepting_the_proposal_for_an_agents_fact_confirms_it` (agent `answer_onboarding`, then `accept_finding`: fact confirmed, previous one superseded, events `accept_finding` and `confirm_fact` with one correlation id, different keys, both as the user); over HTTP `test_accepting_a_proposal_returns_what_its_command_changed`. (c) the table rows for `complete_deadline`, and `test_completing_a_deadline_that_is_not_tracked_is_409` over HTTP for both statuses. `just lint test` green: 802 backend tests, mypy clean on 79 files. Mutation checks by hand (15, one at a time): 14 failed a test; the user lock in `dismiss_finding` is not covered (it locks one row, so nothing deadlocks without it; kept for the lock-order rule).
- Owner decisions (2026-09-30, ADR-0008 amendment): a deadline command the user calls closes the findings that asked to resolve that deadline (`deadline_found` and agent proposals to track or dismiss it): accepted if they asked for the command the user ran, dismissed otherwise. `accept_finding` runs a follow-up only for `agent_proposal`; accepting a `deadline_found` finding doesn't track. `dismiss_finding` changes only the finding. `track_deadline` and `dismiss_deadline` use `handles_proposals=True`.
- Behaviour: `_deadlines.resolve_deadline` is the body of all three deadline commands: user lock, load for update, lifecycle check, then either the proposal (agent; deadline as related object, nothing else changes) or the status change plus `_clear_inbox`. `complete_deadline` dismisses every finding that asked for tracking or dismissing. Only `status` and `updated_at` change; no date logic (a deadline past its due date can be tracked or completed; `missed` is phase 4's). `accept_finding` marks the finding accepted, then dispatches; its result is the finding followed by the follow-up's objects. A refused follow-up refuses the whole command (tested: resolved object, unknown object, another user's object, input that doesn't fit, unknown command, system-only command).
- Outside the file list: `commands/_case.py` (`lock_case_file`, renamed from `_facts.lock_facts`, and `touched_at`, both moved from `_facts.py`; the four fact commands changed imports and the call only), `commands/_findings.py`, `commands/_deadlines.py`; `commands/__init__.py`; test helpers `seed_deadline`, `seed_finding`, `read_deadlines`; `committed` cleanup deletes deadlines; tests added to `test_commands_api.py`, `test_commands_concurrency.py`, `test_commands_registry.py`.
- Concurrency: every command here takes the user lock first (user → object → findings). `test_accepting_a_proposal_while_resolving_its_object_applies_it_once` commits for real for `confirm_fact` and `track_deadline` against `accept_finding`; removing the lock from `accept_finding` or the deadline commands made it fail with a deadlock in the mutation runs (timing-dependent, not guaranteed).
- Review (reviewer agent): no blockers. Fixed: a test that a stored proposal can't reach another user's fact or deadline, replay test for an agent's call, `COMPLETE_DEADLINE` moved next to the other names, ADR line for phase 4, stale `lock_facts` mention. Not fixed, see below.
- Open, framework (predates 1.7, found in review; observed by the reviewer with real commits for `dismiss_finding` and `track_deadline`, not re-run by me): two concurrent requests with the same idempotency key on a command that makes a status transition give one result and one 409 `invalid_transition` instead of a replay. The key lookup runs before the handler waits for the user lock, and the loser then finds the row already resolved. State is right (applied once, one event) and a later retry replays; ADR-0008 says the stored result is returned. Also affects the 1.6 fact commands. Fix in `dispatch()`: on a `CommandError`, look the key up again in a fresh transaction and replay a matching event; add a `_twice` test for a transition command. In `STATUS.md`; do before 1.11. Fixed 2026-10-02 (ADR-0008 amendment; `test_concurrent_duplicates_of_every_user_command_replay`).
- Open: a stored proposal that no longer fits its command surfaces the follow-up's error as `accept_finding`'s (422 with a `body` location that isn't in the request, 404 `unknown_command`, or 403). Nothing is written and no values leak; it matters once a command's input model changes while proposals are open. `_deadlines._asked_for` and `_facts.close_proposals` match the stored input by dict equality, which has the same weakness. `_facts.close_proposals` could use `_findings.resolve_finding` (left to keep 1.6 untouched).
- For 1.8: `touched_at` and `lock_case_file` are in `commands/_case.py`.
- For 1.9: a proposed fact or deadline can exist without an inbox finding (after `dismiss_finding`), so `/v1/file` and the timeline must offer confirm/dismiss and track/dismiss on the object itself. The "deadline found" card's buttons call `track_deadline` and `dismiss_deadline`. The prototype's "Undo" on a tracked or dismissed deadline has no lifecycle path.
- For phase 4: `deadline_found` findings must list the deadline in `related_objects`; the system command that marks a deadline missed must take the user lock and clear the inbox like `_clear_inbox`; dismissing or completing a deadline should cancel its scheduled notifications.
- Owner review (2026-10-01): the deadline and finding rules and their consequences listed in `STATUS.md` (inbox clearing, completing clears every open track/dismiss finding, no date logic, no "Undo" path) are approved as they are.

## 1.8 Draft commands
Status: done
Depends on: 1.4
Suggested model: sonnet medium
Parallel: yes (with 1.5–1.7, 1.9, 1.10)

- `create_draft` (user; agent direct): a v1 draft type code, optional source object (must belong to the user), status drafting.
- `update_draft_fields` (user; agent direct): merges a string-to-string field map; allowed in drafting and ready, an edit in ready returns the draft to drafting. Per-type field validation arrives with the catalog specs in phase 7 (note it).
- `advance_draft_status` (user only): transitions from 1.1; `submitted_at` from the clock on submit. `reply_due` stays empty until the deadline engine (phase 4).

Files: `backend/src/raindeer/commands/{create_draft,update_draft_fields,advance_draft_status}.py`, `backend/tests/commands/**`

Done when:
- [x] Full lifecycle drafting → answered passes; skipping a step → 409; agent calling `advance_draft_status` → 403; another user's source object → 404
- [x] An agent's `create_draft` executes directly and its event has actor kind `agent`
- [x] Draft `fields` and `body` are ciphertext in raw rows

Notes:
- Evidence: (a) `tests/commands/test_commands_drafts.py::test_a_draft_from_start_to_answered` (create from a decision, edit, ready, edit again → drafting, ready, submitted, awaiting, answered; one user event per step, `submitted_at` set once, `reply_due` empty); `test_transitions` covers all 25 (from, to) pairs, refused ones raise `TransitionNotAllowedError` with the row unchanged and no event; `test_an_agent_may_not_advance_a_draft` (`ActorNotPermittedError`, no finding, no event); `test_another_users_source_is_not_found` for all eight source types, as user and agent. Over HTTP: `test_commands_api.py::test_draft_errors_over_http` (409 `invalid_transition`, 404 `not_found`), `test_a_draft_over_http`. (b) `test_an_agents_create_draft_runs_directly`: draft created, no finding, event actor `agent`/`test_agent`. (c) `test_a_drafts_fields_are_stored_as_ciphertext` (raw `fields` is bytes without the sentinel text or field name, also when empty) and `test_an_edit_keeps_the_drafts_text_as_ciphertext` (seeded `body` and `translation` stay ciphertext after an edit rewrites the row; no phase 1 command writes `body`). `just lint test` green: 966 backend tests, mypy clean on 83 files. Hand mutations (25, one at a time): 22 failed a test at first; the three single-lock mutations passed until the lock tests below were added, after which they fail too.
- Owner decisions (2026-09-30, ADR-0008 amendment): source objects are document, decision, benefit, fact, deadline, obligation, finding or scenario (other types → 422 `literal_error` at `source_object.type`); fields can be set to empty text but not removed; `advance_draft_status` may also take `ready` back to `drafting`.
- Behaviour: `advance_draft_status` names the target status (`ready` has two exits). `submitted_at` is `touched_at(ctx, draft)`, the command's time but never earlier than the draft's last change. Every accepted edit of a `ready` draft returns it to `drafting`, also an agent's or one with unchanged values. `update_draft_fields` takes 1 to 50 fields per call, names are lowercase identifiers up to 64 characters, texts up to 10,000 characters (agent's limits, not from the plan); a refused map is reported as one `value_error` at `fields`, because Pydantic would locate a bad entry by its client-chosen name. Two `create_draft` calls with different keys make two drafts (no dedupe). `body` and `translation` are never touched.
- Locks: all three commands take the user lock (`lock_case_file`), then the draft row (`_drafts.load_draft`); `create_draft` takes the user lock too, so it stays ordered against the user's other commands and 1.10's deletion. `test_commands_concurrency.py`: `test_concurrent_edits_of_one_draft_both_land`, `test_draft_commands_take_the_user_lock` (another transaction holds `FOR NO KEY UPDATE` on the user) and `test_draft_commands_lock_the_draft` (`FOR KEY SHARE` on the draft, which conflicts only with the command's `FOR UPDATE`, not its `UPDATE`).
- Outside the file list: `commands/_drafts.py`, `commands/__init__.py`, `commands/_case.py` docstring; test helpers `seed_draft`, `read_drafts`, `seed_source` (one object per source type) in `command_support.py`; `committed` cleanup deletes drafts; tests in `test_commands_api.py` (incl. the OpenAPI shape), `test_commands_concurrency.py`, `test_commands_registry.py`; ADR-0008 amendment.
- Review (reviewer agent): no blockers. Fixed: lock tests (the three single-lock mutations), stale `lock_case_file` docstring, a test that relied on a seeded draft without saying so. Not fixed: the merged field map is unbounded across calls (below); `create_draft` decrypts the source object only to check that it exists (an owner-scoped `exists(id)` would avoid it; not urgent).
- For phase 7: per-type field validation comes with `docs/catalog/drafts/<type>.yaml`; until then any identifier is accepted as a field name. The merged map has no cap across calls (50 fields × 10,000 characters per call, repeatable, also by an agent in `direct` mode) — the cap is a product rule for the owner. Field texts an agent writes are free text: the catalog or the drafter must make sure no amount or date shown to the user comes from a model (AGENTS.md rule 1). An edit doesn't invalidate a generated `body`; decide whether it should. OpenAPI describes `UpdateDraftFields.fields` with `patternProperties`: check the phase 8 client generator handles it.
- For 1.9: `/v1/drafts` shows `submitted_at` as the time the user marked the draft submitted, not a confirmed delivery. For 1.10: a draft's `source_object` is a type and id without a foreign key (it can point to eight tables), so deletion order doesn't depend on it.
- Owner review (2026-10-01): the draft rules listed in `STATUS.md` (per-call limits of 1 to 50 fields, 64-character names, 10,000-character texts; every accepted edit of a `ready` draft returns it to `drafting`; `submitted_at` as marked by the user; no dedupe) are approved. The total cap across calls stays open (`STATUS.md`, Later).

## 1.9 View query endpoints
Status: done
Depends on: 1.4
Suggested model: sonnet high
Parallel: yes (with 1.5–1.8, 1.10)

- Read models in `queries/`, one module per view, with typed Pydantic response models; decryption through repositories.
- `GET /v1/now` (findings inbox, upcoming deadlines, benefit summary, drafts needing action), `/v1/benefits`, `/v1/timeline` (deadlines, obligations, draft reply dates by date), `/v1/documents` and `/v1/documents/{id}` (the list endpoint is new; the plan had only detail), `/v1/decisions/{id}`, `/v1/scenarios`, `/v1/drafts`, `/v1/file` (facts with provenance), `/v1/catalog` (draft types, onboarding spec; document and scenario types stay empty until phases 3 and 6).
- Shapes follow the prototype (`docs/design/prototype/`: Main, Benefits, Timeline, Drafts). Every value carries its provenance kind; days remaining are computed in Europe/Helsinki from the injected clock.

Files: `backend/src/raindeer/queries/**`, `backend/src/raindeer/api/queries.py`, `backend/tests/queries/**`

Done when:
- [x] Each endpoint has tests with seeded data and with an empty case file, and a test that another user's data never appears
- [x] No response model has untyped `dict` or `Any` fields
- [x] Days-remaining test where UTC and Helsinki dates differ (e.g. 23:30 UTC)

Notes:
- Evidence: (a) seeded data per endpoint in `tests/queries/test_queries_{now,timeline,benefits,documents,drafts,file,catalog}.py`; empty case file: `test_queries_api.py::test_an_empty_case_file` (all seven list views) and `test_an_unknown_id_is_404` (both detail views; the catalog is static); `test_another_users_data_never_appears` seeds a full case file for two users, fetches every list view and both details as user A, asserts A's marker and ids appear and none of B's marker, ids or user id do, and B's document and decision ids give 404 `not_found`; every route is 401 without a principal. (b) `test_no_view_schema_accepts_untyped_values` walks every component reachable from a view route's 200 response (annotation-only schemas such as Pydantic's `Any`/`object`, `additionalProperties: true`, untyped objects); `test_the_untyped_check_finds_every_way_to_accept_anything` shows the check catches `Any`, `object`, `dict[str, Any]`, `list[Any]`, `Any | None` and bare `dict`; `test_every_field_of_a_view_schema_is_required`. (c) `test_queries_timeline.py::test_days_remaining_count_from_the_helsinki_date`: 22:30 UTC on 30 September (1 October in Helsinki, 0 days), 20:59 UTC (still 30 September, 1 day), and after the switch to winter time. `just lint test` green: 1072 backend tests, mypy clean on 95 files (now with `raindeer.queries.*` under the strict flags). Hand mutations (23, one at a time, each failed a test): UTC date for today, untyped draft fields, agent input exposed, defaults not required, a missing fact action, unverified citations shown, deadline filters, coming-up rules, inbox filter and order, benefit provenance and total, document fact filter, superseded decision, file history, review texts served, unchecked fact keys and `show_if` codes, a missing user not 404, and the "deadline found" card rules.
- Layout: `queries/_view.py` (`ViewContext`, `open_view`, `Sourced[T]`, `DueDate`, `UserAction` and action lists derived from the 1.1 lifecycles), `queries/_items.py` (facts, timeline entries, decision summaries; provenance rules), one module per view, `api/queries.py` (GET routes, `operation_id` per view, tag `views`). Views reuse `CommandServices` (session factory, key provider, clock) through `get_command_services`; repositories do the user scoping and decryption; filters run in Python on `list()` results (no repository changes).
- Shapes: values shown to the user carry provenance (`Sourced` or `DueDate` with `days_remaining`); facts carry it per item. Objects carry `actions` (user commands their status allows); `test_queries_actions.py` dispatches every candidate command for every status of facts, deadlines, findings and drafts, and only the offered ones run (the others are 409), also each `advance_draft_status` target against `next_statuses`. A "deadline found" card offers `track_deadline`/`dismiss_deadline` with `actions_on` = its deadline while that deadline is proposed (1.7 note; following it clears the card, tested over HTTP); otherwise the card offers `accept_finding`/`dismiss_finding` on itself. Left out to keep the types closed: an `agent_proposal`'s stored input (the target is in `related_objects`), a deadline's `rule_inputs`, scenario inputs and results (phase 6), a document's storage key and checksum. Rules chosen (provenance, `/v1/now`) are under "Needs owner review" in `STATUS.md`.
- Catalog: `queries/catalog.py` reads `docs/catalog/onboarding.yaml` with `yaml.safe_load` into a typed spec (unknown fields, unknown fact keys and `show_if` codes outside the key's code list are refused) at `create_app`, so a broken spec stops startup (tested). Types, units and codes come from the registry; `text_en`/`help_en` aren't served. Draft types are codes; document and scenario types are empty lists. Reading from the repository checkout is owner-approved for now (container case parked in `STATUS.md`).
- Outside the file list: `domain/base.py` sets `json_schema_serialization_defaults_required=True` on `DomainModel`, so response schemas mark defaulted fields (a finding payload's `kind`, `Money.currency`) required; request schemas are unchanged, but FastAPI now emits separate `-Input`/`-Output` schemas for `Money`, `DatePeriod` and the fact value types. `api/app.py` (catalog at startup, router), `pyproject.toml` (`types-pyyaml` dev dependency, owner-approved; `raindeer.queries.*` strict), `uv.lock`.
- Review (reviewer agent): no blockers. Fixed: the untyped-schema check missed `Any`/`object` fields (test strengthened, with a self-test); the "deadline found" card offered `accept_finding`, which only marks it accepted (now `actions_on` the deadline); inbox order by `(created_at, id)`; `show_if` codes checked against the registry. Not fixed: views read at READ COMMITTED, so a command committing between two reads of one view can show half its change (e.g. `/v1/now` may miss a deadline tracked in between, in neither inbox nor coming up). REPEATABLE READ can't be set inside the tests' shared savepoint transaction; parked in `STATUS.md`. Also noted for later: OpenAPI names (`Sourced_date_`, `-Input`/`-Output`) for the phase 8 client; `CaseRepository._to_model` would put decrypted values into a `ValidationError` text if a stored row ever failed validation (predates 1.9, parked).
- For 1.10: provenance (`/v1/provenance/{type}/{id}`) is separate; `/v1/file` shows only open facts and `supersedes_id`, so history is the provenance endpoint's. Add the router next to `queries.router` in `api/app.py`.
- For 1.11: generate and commit `backend/openapi.json` once 1.10's routes exist; the 1.9 tests already check the view schemas.
- Owner review (2026-10-01): the provenance rules are approved: a fact's value carries the fact's `source_type`; a decision's dates, period and amount are `document`; benefit amounts and periods are `calculated`, or `estimated` for `maybe_eligible`; deadline due dates, obligations' next dates and drafts' reply dates are `calculated`; a draft's `submitted_at` is `user`; finding payloads are passed on unwrapped; a decision's `appeal` and `legal_basis` have no badge of their own. The `/v1/now` rules (inbox order, the "deadline found" card, coming up with at most 5 entries, `open_deadline_count`, the expected total of `paid` and `changed` benefits, drafts needing action = `drafting` and `ready`) and the other view choices (dismissed deadlines hidden, only open facts in `/v1/file`, only verified citations, agent proposals without their stored input) are approved too.

## 1.10 Provenance, export and account deletion
Status: done
Depends on: 1.4, owner: ADR-0009 accepted
Suggested model: opus high
Parallel: yes (with 1.5–1.9)

- `GET /v1/provenance/{type}/{id}`: the origin chain (creating event and actor, source such as onboarding answer or corrected fact; unknown sources shown as unknown).
- `export_case_file` (user only): JSON bundle of every user-owned object, decrypted, with a schema version. Stored files are added in phase 3.
- `delete_account` (user only, input requires an explicit confirmation flag): exactly as in ADR-0009, one transaction.
- A test helper lists user-owned tables from SQLAlchemy metadata, so a new table missing from export or deletion fails the tests.

Files: `backend/src/raindeer/queries/provenance.py`, `backend/src/raindeer/commands/{export_case_file,delete_account}.py`, `backend/tests/**`

Done when:
- [x] Provenance tests for an onboarding fact, a corrected fact and a confirmed agent-proposed fact
- [x] Export contains every seeded object; counts per table match the metadata-driven list
- [x] After deletion: no rows with the user's id except the tombstone and one event; ciphertexts captured before deletion can't be decrypted; a new login with the same `sub` gets a new, empty user
- [x] Adding a user-owned table to the metadata without export and deletion coverage makes a test fail

Notes:
- Evidence: (a) `tests/queries/test_queries_provenance.py`: `test_an_onboarding_answer`, `test_a_corrected_fact` (two-step chain), `test_a_confirmed_agent_proposed_fact` and `test_a_proposal_accepted_from_the_inbox`, plus a repeated answer, an unknown source, a draft, another user's object and unsupported types. (b) `tests/db/test_db_user_tables.py::test_export_contains_every_seeded_object`: one sample in each of the 13 case tables for two users; exported ids equal the seeded ids per table, counts equal the database rows, only the owner's register event, sentinels decrypted; over HTTP in `test_commands_export_case_file.py` (bundle, left-out fields, event without values, replay, 404 after deletion, typed `ExportResult`). (c) `test_deletion_leaves_only_the_tombstone_and_its_event` (every user-owned table from the metadata: 0 rows, `events` 1; the other user untouched); `test_ciphertexts_captured_before_deletion_cannot_be_decrypted` (encrypted values of all 10 tables with encrypted columns captured and opened with the user's key before; afterwards no wrapped key left anywhere and the views are 404); `test_commands_auth.py::test_after_deletion_the_same_login_gets_a_new_empty_user` (signed token, HTTP) and `test_commands_delete_account.py::test_the_same_subject_registers_a_new_empty_user`. (d) `test_export_and_deletion_cover_every_user_owned_table` and `test_a_new_user_owned_table_fails_the_export_check` (a `widgets` table with `user_id` added to a copy of the metadata is reported missing from the export; deletion includes it on its own). `just lint test` green: 1154 backend tests, mypy clean on 101 files. Hand mutations (14, one at a time, each failed a test): the proposal and onboarding locks removed together (the original code: 3 tests), no lock in `record_proposal`, no status check in `lock_user`, plain read instead of `FOR SHARE` in the export, `delete_account` without `exclusive`, a payload hash on the deletion event, no tombstone replay, replay ignoring the key, unfiltered event history, no supersedes walk, source ignoring the command, events not deleted.
- Owner decisions (2026-10-01): replaying `delete_account` returns the tombstone's event; a replayed export writes no event and returns a current bundle; the bundle leaves out `user_keys`, payload hashes, idempotency keys and the Keycloak subject, events are in; the tombstone's `origin_event_id` stays NULL. User lock: option B (lock in each path), not the dispatcher, because a dispatcher lock would deadlock the handler-level concurrency tests. ADR-0008 and ADR-0009 amended.
- Layout: `commands/delete_account.py` (`confirm: Literal[True]`), `commands/export_case_file.py` (records the export under the user lock, result lists no objects), `db/repositories/deletion.py` (`case_tables(metadata)`, `delete_user_rows`), `queries/export.py` (`ExportBundle`, `ExportResult`, `EXPORTED_TABLES`), `queries/provenance.py`, `CASE_REPOSITORIES` (object type → repository) in `db/repositories/case_file.py`, `EventRepository.list_about` (JSONB containment on `result`), `UserRepository.get_for_share`. Test helper: `tests/db/user_tables.py`.
- Framework: `CommandSpec.deletes_user` (user-only commands; event without payload hash; with no key left, a call with the same idempotency key replays the tombstone event, anything else is 404). `commands/_framework/locks.lock_user` holds the user lock and refuses a user that isn't active; `lock_case_file` and `record_proposal` use it, `answer_onboarding` locks before its proposing branch, and `update_preferences` checks the status. Correction to the session plan: `track_deadline`/`dismiss_deadline` already locked before proposing; the unlocked paths were `answer_onboarding._propose` and the dispatcher's generic `record_proposal` branch (used only by fake commands today).
- Export route: `/v1/commands/export_case_file` has its own endpoint (`ExportResult`: `event_id`, `replayed`, `bundle`); the generic error mapping is shared (`_dispatch`). The bundle is read after the command, in a transaction holding `FOR SHARE` on the user row, so it includes the export's own event and waits for a running command (tested). Domain models are exported as they are, so `Extraction.payload`, finding payloads, draft fields and chat tool calls are JSON values in the schema.
- Provenance: `chain` = the object, then (facts) each fact it replaced via `supersedes_id`. Each step: `origin` (creating event: command, actor kind, agent or job name, time), `history` (every event whose result lists the object, oldest first) and, for facts, `source`: `onboarding_answer` or `correction` by the origin command for user-stated facts, otherwise `unknown` (document sources come with intake, phase 3). `user` and `event` types, missing and other users' objects are 404; a type outside `ObjectType` is 422.
- Outside the file list: `api/commands.py`, `api/queries.py`, `commands/_framework/{dispatch,registry,propose,locks}.py`, `commands/{_case,answer_onboarding,update_preferences,__init__}.py`, `db/repositories/{__init__,case_file,users}.py`; tests in `test_commands_{auth,concurrency,registry}.py` and `test_queries_api.py`.
- Review (reviewer agent): no blockers. Fixed: `delete_account` locked the user `FOR NO KEY UPDATE` and was upgraded to `FOR UPDATE` only when clearing `keycloak_sub`, so a future writer that inserts before taking the user lock could deadlock with it or leave a row (or fail its commit); it now takes `FOR UPDATE` first (`lock_user(..., exclusive=True)`, `test_deletion_waits_for_a_row_being_inserted`, ADR-0008 amendment); `lock_user` returns the user; test comments and the ciphertext test's last check (views 404 instead of a random key). Not fixed: `users.origin_event_id` has no index, so each deleted event scans `users` for the `SET NULL` (needs a migration; parked in `STATUS.md`); an agent-proposed fact's provenance source was `onboarding_answer`; owner decision (2026-10-01): a fact whose origin event's actor is an agent has source `agent_proposal`, also once the user confirmed it (`test_a_confirmed_agent_proposed_fact`, `test_a_proposal_accepted_from_the_inbox`, `test_a_corrected_agent_proposal`). The fact's provenance badge in the views stays `user` (1.6 rule).
- Known gaps: a concurrent duplicate `delete_account` got 404 instead of a replay (same class as the concurrent-duplicate item before 1.11; fixed 2026-10-02 with it: on `ObjectNotFoundError` or `TransitionNotAllowedError` the dispatcher looks the key up again in a fresh transaction, ADR-0008 amendment, tests `test_concurrent_duplicates_of_every_user_command_replay`, `test_a_duplicate_replayed_after_refusal_runs_no_effects`, `test_a_racing_call_with_the_same_key_and_another_input_conflicts`). An HTTP retry after a committed deletion registers and deletes a new empty user (ADR-0009 amendment; the frontend signs out, phase 8).
- For 1.11: `openapi.json` now includes `ExportResult` and `ProvenanceView`; the integration test's export → delete steps can use `POST /v1/commands/export_case_file` and `delete_account` with `{"confirm": true}`.

## 1.11 Phase integration test and wrap-up
Status: todo
Depends on: 1.5, 1.6, 1.7, 1.8, 1.9, 1.10
Suggested model: sonnet medium

- `tests/integration/test_phase1_flow.py` over HTTP with test-signed tokens: onboarding → agent-proposed fact → confirm and correct → create draft → update fields → advance to answered → export → delete; events checked after every step.
- Dump test: `COPY … TO STDOUT` of every case-file table, asserting none of the seeded sentinel strings appear. Once, manually: `pg_dump` of the dev database, result in Notes.
- `just openapi` writes `backend/openapi.json`; CI fails if it's out of date (the contract for phase 8's generated client).
- README: how to call the API locally with `just token`; tick the phase criteria; update `STATUS.md`.

Files: `backend/tests/integration/**`, `backend/openapi.json`, `justfile`, `.github/workflows/ci.yml`, `README.md`

Done when:
- [ ] Integration test and dump test pass in CI
- [ ] Manual `pg_dump` check recorded in Notes
- [ ] CI fails when `openapi.json` is stale (checked once, then reverted)
- [ ] Every phase criterion ticked with evidence
