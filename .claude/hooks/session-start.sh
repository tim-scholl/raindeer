#!/usr/bin/env bash
# Adds the current project state to the start of every Claude Code session.
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

if [ -f STATUS.md ]; then
  echo "=== STATUS.md (first 40 lines) ==="
  head -n 40 STATUS.md
fi

branch=$(git branch --show-current 2>/dev/null)
[ -n "$branch" ] && echo "Git branch: $branch"

dirty=$(git status --short 2>/dev/null | wc -l | tr -d ' ')
[ "${dirty:-0}" != "0" ] && echo "Uncommitted changes: $dirty file(s)"

echo "Start with /start-session (or /plan-phase N for a planning session)."
exit 0
