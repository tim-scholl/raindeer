# Status

_Last updated: 2026-09-28 (task 0.2)_

**Phase:** 0 — Foundations (in progress)
**Next:** Task 0.3 — core services in Docker Compose (`docs/tasks/phase-0.md`)
**Then:** Task 0.4
**Branch:** `phase-0/foundations`

## Owner actions needed

- [X] Export the two Claude Docs as Markdown into `docs/product-concept.md` and `docs/implementation-plan.md`
- [X] Install Docker (with Compose), Git, uv, Python 3.12, Node 22 LTS, pnpm, just — before task 0.1
- [ ] Create `.env` from `infra/compose/.env.example` — mid-task 0.3 (the agent stops and asks)
- [x] Review and accept or amend ADR-0008, ADR-0009, ADR-0010 — before task 1.1
- [ ] Fill in `docs/local-environment.md` — before phase 2 (model tags, Unraid host)

Full list: `docs/owner-checklist.md`

## Decisions needed

- (none)

## Needs owner review

- (none yet — task 1.1 adds the fact key registry, task 1.6 the onboarding questions)

## Later / parked ideas

- Backups vs. key destruction: a backup still holds the wrapped data key, so it can decrypt deleted users' data. Pick a separate key store or post-restore deletion replay before staging (ADR-0009, phase 9).
- Transactional job enqueue (Procrastinate in the command transaction) or an outbox over `events` — decide before phase 3 relies on after-commit effects (ADR-0008).
- System commands for engines and jobs: recompute benefits (6), propose deadlines (4), create notifications (4), document status changes (3).
- Undo for agent actions that execute directly (e.g. a `discard_draft` command) — phase 7 or 8.
- Deleting the Keycloak account together with `delete_account` — phase 8 or 9.
- Postgres row-level security as a second layer under the repositories' user scoping — phase 9.

## Session log

Newest first, 3–6 lines each: date, task, model and effort, what was done, anything left open.

- 2026-09-28 — Task 0.2 task runner, Opus 5.5. Root `justfile`: `lint` (Ruff, Ruff format, mypy, ESLint, typecheck, Prettier) and `test` (pytest, Vitest) via public backend/frontend helper recipes; `up`/`down` call the 0.3 compose file (fail until then); `migrate`, `eval`, `smoke-models` print placeholders. Checked that injected pytest, Vitest, Ruff and ESLint failures each make the recipe exit 1.
- 2026-09-28 — Task 0.1 scaffold, Opus 5.5. uv backend with the 18 planned packages, Ruff, mypy (strict flags for domain/engines/commands via overrides), pytest + layout test. Next.js 16.3.6 frontend (App Router, TS strict, Tailwind 4, ESLint + Prettier, Vitest), shadcn/ui on Radix (owner's choice). All checks green; reviewer's blocker fixed (`typecheck` runs `next typegen` first so it passes on a fresh clone). Versions and gotchas in the task notes; pnpm 12 rejects `-s`.

- 2026-09-28 — Phase 1 planning follow-up, Opus high. Owner accepted ADR-0008–0010 and decided findings are stored as kind + payload and rendered through i18n; recorded as ADR-0011 (Accepted), referenced from task 1.1. Nothing open for phase 1 planning.
- 2026-09-28 — Phase 1 planning (`/plan-phase 1`), Opus high. Wrote `docs/tasks/phase-1.md` (11 tasks) and Proposed ADR-0008 (commands), ADR-0009 (encryption, deletion), ADR-0010 (auth); ADR-0007 stays reserved for 0.3's object storage choice. Owner decided: document upload stays in phase 3, scenario commands move to phase 6, deleted accounts keep only a tombstone event, PyJWT[crypto] approved. Phase 0 fixes: confidential Keycloak client and two test users, `raindeer_test` database, `.env` as the 0.3 prerequisite instead of hosts, Procrastinate schema via `just migrate`. Open: finding-text decision above.
- 2026-09-27 — Repository bootstrapped: CLAUDE.md, AGENTS.md, STATUS.md, ADRs 0001–0006, phase 0 tasks, Claude Code skills, subagents and hooks, prototype screens. No application code yet.
