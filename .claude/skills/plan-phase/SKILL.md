---
name: plan-phase
description: Planning session — turn one phase of the implementation plan into session-sized tasks, check the specs for gaps, and propose ADRs. With `orchestrated`, plan it for one `/run-phase` run and settle its decisions up front. No application code.
disable-model-invocation: true
argument-hint: "<phase number> [orchestrated]"
model: opus
effort: high
---

Arguments: $ARGUMENTS (the phase number N, and `orchestrated` when the phase runs as one `/run-phase N` session)

## Current status

!`cat STATUS.md 2>/dev/null`

## Existing task files and ADRs

!`ls docs/tasks docs/adr 2>/dev/null`

## Instructions

1. Read `docs/implementation-plan.md` (phase N and everything it depends on: data model, commands, stack), the relevant parts of `docs/product-concept.md`, all accepted ADRs, and the task files of earlier phases including their Notes.
2. Look at what already exists in the code (read only). Compare it with the plan.
3. List gaps, contradictions, risks and questions for me. If an answer changes how the phase is split, ask and wait.
4. If an earlier phase's task file exists but hasn't started, sanity-check it and propose fixes.
5. Write `docs/tasks/phase-N.md` in the format of `docs/tasks/README.md`:
   - ordered tasks, each fitting one session, with files, dependencies, owner prerequisites and checkable "Done when" criteria
   - a suggested model and effort per task
   - tasks that could run in parallel worktrees once their contracts exist, marked `Parallel: yes`
   - phase-level "done when" criteria at the top
6. Write ADRs with status "Proposed" for decisions the phase needs (use `docs/adr/0000-template.md`).
7. Orchestrated phases only (the arguments include `orchestrated`; format in `docs/tasks/README.md`, "Orchestrated phases"):
   - `Execution: orchestrated` and the branch name at the top of the file.
   - Per task, binding for the run: `Model:` (model and effort, chosen by what the task needs:
     the legend in `docs/tasks/README.md`), `Owns:` (the files only it changes), `Depends on:`,
     `Parallel:` group if any, and `Checks:` beyond `just lint test`.
   - An "Up-front decisions" section: every decision the tasks would otherwise stop on between
     sessions (open spec questions, ADR choices, legal values and their sources, reference data,
     scope cuts, dependencies, owner actions the run needs), each with your recommendation.
     Walk the owner through them in this session and record each answer with its date. A spike
     whose outcome steers later tasks gets its decision rule written down here, so the run can
     apply it; its ADR then stays "Proposed" until the owner's review.
   - The owner prerequisites the run needs, as owner checklist items.
   - Empty "Decision log" and "Run summary" sections for the run to fill.
   The plan isn't ready for `/run-phase` until every up-front decision is answered and the ADRs
   it depends on are accepted; say which are still open.
8. Update `STATUS.md` ("Next", owner actions, decisions needed, session log) and commit as `plan: phase N tasks`.

Don't write application code in this session.
