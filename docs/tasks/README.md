# Task files

One file per phase: `phase-N.md`. Each task fits one agent session (roughly 1–3 hours of work).
A task too big for one session is split before it starts.

## Format

```markdown
## N.M Short imperative title
Status: todo | in progress | done | blocked
Depends on: N.K, owner: <checklist item>
Suggested model: sonnet medium | opus high | …

What to build, in 2–5 bullets.

Files: the main paths created or changed.

Done when:
- [ ] Concrete, checkable criterion (a command that passes, a test that exists, a behaviour you can see)
- [ ] …

Notes: deviations, decisions and follow-ups, added while working.
```

## Rules

- Acceptance criteria are checkable. "Works well" is not a criterion; "`just test` passes and covers X" is.
- Tick criteria only with evidence. A failing criterion keeps the task open.
- Record deviations from the plan under Notes, and in an ADR if they're architectural.
- Tasks that can run in parallel worktrees are marked `Parallel: yes` once their contracts exist.

## Orchestrated phases

A phase planned with `/plan-phase N orchestrated` is implemented in one `/run-phase N` session:
an orchestrator hands each task to an `implementer` subagent, checks, reviews and commits it, and
continues without waiting for the owner between tasks. The file then also has:

```markdown
Execution: orchestrated
Branch: phase-N/<short-name>

## Up-front decisions
- [x] Question — options — recommendation — owner's answer (date)

## Decision log
(filled during the run: date, task, question, options, choice, reason, reversible, owner to confirm)

## Run summary
(filled at the end of the run)
```

and per task, instead of `Suggested model`:

```markdown
Model: opus high            # binding: the orchestrator starts the implementer with it
Owns: backend/src/raindeer/engines/housing.py, backend/tests/engines/test_housing.py
Depends on: 6.2
Parallel: A                 # tasks of one group with disjoint Owns may run in worktrees at once
Checks: just eval rules     # beyond just lint test
```

A phase may add `Run mode: fast` under `Branch:` (owner, 2026-11-21): each task runs only its
own `Checks:`, the full `just lint test` and the review run at the `Checkpoint:` lines the file
places between tasks and at the phase end, a task marked `Review: own` is reviewed on its own, and
`STATUS.md` is updated at checkpoints (`.claude/skills/run-phase/SKILL.md`, "Fast mode").

A task is still one session's worth of work; the run is many of them in a row. Every decision
the owner would otherwise take between tasks is asked in the planning session; what comes up
during the run is decided by the orchestrator's recommendation and logged for the owner's review.

## Suggested model legend

- `opus high` / `opus xhigh`: design-heavy or correctness-critical work (domain model, engines, security, prompts).
- `sonnet medium`: implementing a clear spec, following established patterns.
- `haiku low` / `sonnet low`: mechanical work (boilerplate, renames, doc updates).
- `fable`: hard debugging, cross-cutting reviews. Selected explicitly; may bill usage credits.
