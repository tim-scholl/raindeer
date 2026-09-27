---
name: start-session
description: Start a work session — load project state and propose a plan for the next task. Run at the beginning of every implementation session.
disable-model-invocation: true
argument-hint: "[task id, optional]"
---

## Current status

!`cat STATUS.md 2>/dev/null || echo "STATUS.md missing"`

## Git

!`git branch --show-current 2>/dev/null; git status --short 2>/dev/null; git log --oneline -8 2>/dev/null`

## Instructions

1. Pick the task: `$ARGUMENTS` if given, otherwise the "Next" line in STATUS.md.
2. Read that task in `docs/tasks/phase-N.md`, then only the parts of `docs/implementation-plan.md`, `docs/product-concept.md` and `docs/adr/` it needs. Don't load the specs whole.
3. Check prerequisites: earlier tasks done, owner actions in `docs/owner-checklist.md`, values in `docs/local-environment.md`. If something blocks the task, say what, and stop.
4. If there are uncommitted changes or a `wip:` commit, explain what state they're in before planning anything new.
5. Make sure you're on the phase branch (`phase-N/<short-name>`); create it from `main` if needed.
6. Reply with:
   - the task and its acceptance criteria in your own words
   - files you'll create or change
   - approach, and the tests you'll write first
   - open questions or assumptions
   - whether it fits one session; if not, a proposed split
7. Wait for my approval before writing code. After approval, set the task's status to "in progress".
