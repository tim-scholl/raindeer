# rAIndeer — instructions for Claude Code

@AGENTS.md

## Where things are

- `STATUS.md` — current phase, next task, blockers, session log. Read it first, update it last.
- `docs/product-concept.md` — what we build and why: user flow, object model, principles.
- `docs/implementation-plan.md` — stack, data model, commands, phases.
- `docs/tasks/phase-N.md` — session-sized tasks with acceptance criteria. Format: `docs/tasks/README.md`.
- `docs/adr/` — architecture decisions. Don't contradict an accepted ADR; propose a new one instead.
- `docs/local-environment.md` — hosts, ports and model tags the owner has set up. No secrets.
- `docs/owner-checklist.md` — manual steps only the owner can do.
- `docs/design/prototype/` — the clickable prototype screens; the visual reference for the frontend.

Read only what the current task needs. The specs are long; don't load them whole every session.

## Session protocol

1. One task per session. Start with `/start-session`, finish with `/end-session`.
2. Plan before code: restate the task, list files, describe the approach and tests, then wait for approval.
   The plan, the ADRs, the phase goals and the task order are the guideline, not fixed. When a task
   shows that something would work better another way or in another order (a split, a reorder, a
   changed criterion, an ADR amendment), recommend it in the plan with the reason and the docs to
   update. The owner decides; nothing deviates without approval.
3. Write tests first for `domain/`, `engines/` and `commands/`.
4. Before finishing: checks green, `/review` run on the diff, task file and `STATUS.md` updated, one commit.
5. Running low on context or time: stop at a clean point, commit with a `wip:` prefix, and write exactly what remains in `STATUS.md`.
6. Never mark a task done while an acceptance criterion fails. Write down what failed and why.

## Don't

- Start the next task or phase unless asked.
- Add a service, dependency, or model name that isn't in the plan without asking; propose an ADR.
- Decide legal rules, benefit parameters or deadline rules on your own. Implement with the source cited and add the item under "Needs owner review" in `STATUS.md`.
- Read or print `.env` files or secrets. Push, force-push or rewrite git history.

## Git

- One branch per phase: `phase-N/<short-name>`.
- Commit messages: `<area>: <what changed>`, with `Task: N.M` in the body. Work in progress: `wip: …`.

## Subagents and skills

- `reviewer` (Opus): independent review of a diff. Use via `/review`.
- `test-runner` (Haiku): runs checks and summarises failures; doesn't fix.
- `eval-runner` (Sonnet): runs eval suites and reports regressions against the baseline.
- `/plan-phase N`: planning session that turns a phase into tasks. No application code in that session.
