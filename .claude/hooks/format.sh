#!/usr/bin/env bash
# Formats a file after Claude edits or writes it. Never blocks: always exits 0.
root="${CLAUDE_PROJECT_DIR:-.}"

file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
[ -z "$file" ] && exit 0
[ -f "$file" ] || exit 0

case "$file" in
  "$root"/backend/*.py)
    if command -v uv >/dev/null 2>&1 && [ -f "$root/backend/pyproject.toml" ]; then
      (cd "$root/backend" && uv run --quiet ruff format "$file" >/dev/null 2>&1)
    fi
    ;;
  "$root"/frontend/*.ts|"$root"/frontend/*.tsx|"$root"/frontend/*.js|"$root"/frontend/*.jsx|"$root"/frontend/*.css|"$root"/frontend/*.json)
    prettier="$root/frontend/node_modules/.bin/prettier"
    [ -x "$prettier" ] && "$prettier" --write "$file" >/dev/null 2>&1
    ;;
esac
exit 0
