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

## Suggested model legend

- `opus high` / `opus xhigh`: design-heavy or correctness-critical work (domain model, engines, security, prompts).
- `sonnet medium`: implementing a clear spec, following established patterns.
- `haiku low` / `sonnet low`: mechanical work (boilerplate, renames, doc updates).
- `fable`: hard debugging, cross-cutting reviews. Selected explicitly; may bill usage credits.
