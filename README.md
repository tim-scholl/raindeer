# rAIndeer

A personal case file for Finnish residents: it reads the user's own documents, explains
decisions, tracks deadlines, simulates changes and prepares drafts the user submits
themselves. It never acts on the user's behalf.

_Tiedä, mihin sinulla on oikeus._

## Documentation

| File | What it is |
| --- | --- |
| `docs/product-concept.md` | Product concept, user flow, object model, feasibility |
| `docs/implementation-plan.md` | Stack, architecture, data model, commands, phases |
| `docs/tasks/` | Session-sized tasks per phase |
| `docs/adr/` | Architecture decision records |
| `docs/design/prototype/` | Clickable prototype screens (reference for the frontend) |
| `docs/owner-checklist.md` | Manual setup steps |
| `docs/local-environment.md` | Hosts, ports, gateway and model providers per alias |
| `STATUS.md` | Where the work stands right now |

## Working with Claude Code

Work happens in short sessions, one task each. The repository is the shared memory:
`STATUS.md` says what's next, `docs/tasks/` says what "done" means, commits record what happened.

1. `claude` in the repository root, then `/start-session`.
2. Approve the plan; the agent implements with tests.
3. `/end-session` — checks, independent review, status update, commit.
4. Review the commit or pull request yourself, answer anything under "Decisions needed".

Plan each phase with `/plan-phase N` (runs on Opus) before starting its tasks.

## Quick start

Filled in during phase 0.
