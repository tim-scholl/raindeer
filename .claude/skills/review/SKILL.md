---
name: review
description: Independent review of the current branch's changes against AGENTS.md and the current task's acceptance criteria.
disable-model-invocation: true
context: fork
agent: reviewer
---

Review the changes on the current branch that aren't on `main` yet, plus any uncommitted changes.

## Scope

!`git branch --show-current 2>/dev/null; git diff --stat main...HEAD 2>/dev/null; git status --short 2>/dev/null`

## Current task

!`grep -m1 -E '^\*\*Next:\*\*' STATUS.md 2>/dev/null`

Find that task in `docs/tasks/` and review the diff against its acceptance criteria and against `AGENTS.md`. Report findings as described in your instructions.
