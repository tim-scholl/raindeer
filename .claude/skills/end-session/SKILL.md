---
name: end-session
description: Finish a work session — run checks, get an independent review, update the task file and STATUS.md, and commit.
disable-model-invocation: true
---

## Changes this session

!`git status --short 2>/dev/null; git diff --stat 2>/dev/null`

## Instructions

1. Run the checks: `just lint test` (before task 0.2 exists, run whatever checks exist). Use the `test-runner` subagent if the output is long. Fix failures or report them.
2. If code changed, get an independent review with the `reviewer` subagent on this session's diff. Fix blocking findings; list the rest.
3. Check every acceptance criterion of the task: pass or fail, with the evidence (command output, test name, file).
4. Update `docs/tasks/phase-N.md`: tick criteria with evidence, set the status, add Notes for deviations and follow-ups.
5. Update `STATUS.md`:
   - "Next" and "Then"
   - anything for "Owner actions needed", "Decisions needed", "Needs owner review" or "Later"
   - a session log entry at the top: date, task, model and effort used, what was done, what's left
   - "_Last updated_" line
6. Commit: `<area>: <summary>` with `Task: N.M` in the body. If the task isn't finished, use a `wip:` prefix and make sure STATUS.md says exactly what remains. Don't push.
7. Tell me in at most five lines: what's done, what's next, and anything I need to do.
