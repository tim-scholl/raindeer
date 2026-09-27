---
name: plan-phase
description: Planning session — turn one phase of the implementation plan into session-sized tasks, check the specs for gaps, and propose ADRs. No application code.
disable-model-invocation: true
argument-hint: "<phase number>"
model: opus
effort: high
---

Phase to plan: $ARGUMENTS

## Current status

!`cat STATUS.md 2>/dev/null`

## Existing task files and ADRs

!`ls docs/tasks docs/adr 2>/dev/null`

## Instructions

1. Read `docs/implementation-plan.md` (phase $ARGUMENTS and everything it depends on: data model, commands, stack), the relevant parts of `docs/product-concept.md`, all accepted ADRs, and the task files of earlier phases including their Notes.
2. Look at what already exists in the code (read only). Compare it with the plan.
3. List gaps, contradictions, risks and questions for me. If an answer changes how the phase is split, ask and wait.
4. If an earlier phase's task file exists but hasn't started, sanity-check it and propose fixes.
5. Write `docs/tasks/phase-$ARGUMENTS.md` in the format of `docs/tasks/README.md`:
   - ordered tasks, each fitting one session, with files, dependencies, owner prerequisites and checkable "Done when" criteria
   - a suggested model and effort per task
   - tasks that could run in parallel worktrees once their contracts exist, marked `Parallel: yes`
   - phase-level "done when" criteria at the top
6. Write ADRs with status "Proposed" for decisions the phase needs (use `docs/adr/0000-template.md`).
7. Update `STATUS.md` ("Next", owner actions, decisions needed, session log) and commit as `plan: phase $ARGUMENTS tasks`.

Don't write application code in this session.
