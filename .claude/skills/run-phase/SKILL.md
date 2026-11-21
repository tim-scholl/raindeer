---
name: run-phase
description: Orchestrated phase — implement a whole planned phase in one session by handing each task to an implementer subagent on the model its plan names, checking, reviewing and committing each, until the phase criteria are met. Resumable. Needs a phase planned with `/plan-phase N orchestrated`.
disable-model-invocation: true
argument-hint: "<phase number>"
model: opus
effort: high
---

Phase to run: $ARGUMENTS

## Current status

!`sed -n '1,12p' STATUS.md 2>/dev/null`

## Git

!`git branch --show-current 2>/dev/null; git status --short 2>/dev/null; git log --oneline -8 2>/dev/null`

## Task files

!`ls docs/tasks 2>/dev/null`

Read the outline of `docs/tasks/phase-$ARGUMENTS.md` first (its headings, `Status:`, `Model:`,
`Depends on:` and `Parallel:` lines, e.g. with `grep -nE`), then only the sections you need.

## Your role

You are the orchestrator. You coordinate; implementer subagents write the code. Keep your own
context small: don't read code broadly or paste long output; read task entries, reports, diffs'
stats and the parts of a diff a decision needs. The run may outlast your context; everything
needed to continue lives in `docs/tasks/phase-$ARGUMENTS.md` and `STATUS.md`, so a new session can
resume with `/run-phase $ARGUMENTS`.

## 1. Preflight (stop if any fails; say what and stop)

- `docs/tasks/phase-$ARGUMENTS.md` exists and says `Execution: orchestrated` at the top, with an
  "Up-front decisions" section in which every item is answered by the owner, and every task has
  `Model:`, `Owns:` and `Depends on:`.
- The phase's ADRs are accepted (or the plan says which may stay proposed, and why).
- Owner prerequisites the plan lists for the run are ticked in `docs/owner-checklist.md`
  (dependencies approved, reference data supplied, …).
- On the phase branch named in the plan (`phase-$ARGUMENTS/<short-name>`); create it from `main`
  if it doesn't exist. Working tree clean, or explain what the uncommitted changes are.
- `just lint test` green before the first task (use `test-runner`). A red baseline is reported,
  not fixed silently.
- Resuming: tasks with `Status: done` are skipped; a task `in progress` is looked at first (its
  files, a `wip:` commit) and continued or restarted, with the reason in the run log.

Then tell the owner in a few lines: the tasks in order, the parallel groups, the models, and
that you're starting. Don't wait for an answer unless something is unclear.

## 2. For each task, in dependency order

1. Set `Status: in progress` in the task file.
2. Start an `implementer` subagent with the task's `Model:` as `model` and its effort as
   `effort` (the plan sets both; this skill is your instruction to pass them). The prompt names
   the phase file, the task id, the branch, the up-front decisions and the decision log entries
   that bear on it, what earlier tasks built that it uses (paths and names, briefly), and the
   report format from the implementer's instructions.
   - Tasks of one `Parallel:` group whose `Owns:` don't overlap may run at once, each with
     `isolation: "worktree"`; the implementer commits in its worktree. At most three at once.
     Everything else runs in this checkout, one at a time. A new worktree has no `.venv` or
     `node_modules`: the prompt tells the implementer to run `uv sync` in `backend/` and
     `pnpm install` in `frontend/` there first, and which tests it may run without the shared
     database.
3. Read the report. A blocking question: decide it if the up-front decisions or ADRs settle it,
   or if it's reversible, inside the plan and not a legal value: take the recommendation that is
   simplest and consistent with the ADRs, log it, and send the answer to the same implementer
   (`SendMessage`). Otherwise it's a stop (section 4).
4. Merge a worktree task into the phase branch (`git merge --squash <its branch>`); on a
   conflict, have an implementer resolve it in this checkout.
5. Checks: `just lint test` through `test-runner`, plus the task's own `Checks:` (e.g.
   `just eval rules` through `eval-runner`). Red: send the failures back to an implementer on the
   task's model. Three rounds without green on the same failure is a stop.
6. Review: the `reviewer` subagent on this task's diff and its criteria. Blocking findings go
   back to an implementer, then checks and review again. Should-fix items: apply the ones that
   are cheap and in scope; list the rest in the task's Notes.
7. Verify each "Done when" item has evidence. Then update the task: tick criteria with evidence,
   `Status: done (<date>)`, Notes (decisions, deviations, what wasn't verified).
8. Commit (`<area>: <what>`, body `Task: N.M`, no Co-Authored-By trailer). Don't push.
9. Update `STATUS.md`: "_Last updated_", "Next" (the next task of the run), and anything for
   "Needs owner review", "Owner actions needed" or "Later". Commit it with the task.
10. Tell the owner one line: task done, commit, anything notable. Then continue without waiting.

### Fast mode (the phase file says `Run mode: fast`)

For phases the owner wants done quickly (owner, 2026-11-21). Steps 1–4, 7, 8 and 10 stay; these
replace steps 5, 6 and 9:

- 5'. Checks per task: only the task's `Checks:` (its own tests, Ruff and mypy on what it
  touched, the frontend's typecheck, lint and the Vitest files it touched), run by the
  implementer and confirmed by you from its report; rerun them yourself only if the report is
  unclear. The full `just lint test` (through `test-runner`) runs at each `Checkpoint:` the phase
  file names and at the phase end. A red checkpoint: give each failure to an implementer on the
  model of the task that owns the failing file, rerun only the failing tests until green, then
  the full suite once more.
- 6'. Review at each checkpoint, on the diff since the previous checkpoint, against those tasks'
  criteria; and per task only for a task marked `Review: own` (engines, legal values). Blocking
  findings go back to an implementer, then that task's checks and a review of the fix only.
- 9'. `STATUS.md` at checkpoints and the phase end, not per task. Task Notes at most five lines.

## 3. Decisions during the run

Every decision you or an implementer takes on the owner's behalf goes in the phase file's
"Decision log": date, task, question, options, choice, reason, reversible (yes/no), and whether
the owner must confirm it at review. Legal values, benefit parameters and deadline rules are
never decided here: implemented only from the up-front decisions or a cited primary source, and
listed under "Needs owner review" in `STATUS.md` with the source.

## 4. Stops

Stop the run (finish or `wip:`-commit the current task cleanly, log why in the phase file and
`STATUS.md`, and tell the owner what's needed) when:

- an owner-only action is needed: a secret or `.env` value, a dependency or service not
  approved up front, running a migration on the dev database, a live model call or spend, an
  account, anything under "Prohibited" or "Explicit permission" in your instructions;
- a decision would change an accepted ADR, the API contract or data model beyond the plan, or
  needs a legal value without a source;
- a criterion still fails after three rounds, or the phase criteria can't be met as planned;
- the plan turns out wrong in a way that changes the split or the order: propose the change.

Don't stop for anything else. Prefer finishing independent tasks before stopping on a blocked one.

## 5. Phase end

1. The phase's integration test and every phase-level "Done when" item with its evidence;
   anything failing stays open with the reason.
2. `just lint test` (and the phase's eval suites) green on the final branch.
3. A `reviewer` pass over the whole phase diff (`main...HEAD`) against the phase criteria and
   `AGENTS.md`. Fix blocking findings; list the rest.
4. A "Run summary" at the end of the phase file: tasks and commits, models used per task,
   decisions taken (pointing to the log) and which need confirmation, owner review items,
   owner actions left (e.g. `just migrate` on the dev database, sign-offs), what wasn't verified.
5. `STATUS.md`: the phase "ready for review", the owner's next steps; the session log entry
   (date, orchestrated run, models, what was done, what's left). Commit.
6. Tell the owner in at most ten lines: done or not, what to review first, what only they can do.
   The owner pushes and opens the pull request.
