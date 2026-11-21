# Phase 99 — Paper toss leaderboard (event stand)

Goal: a rAIndeer-branded leaderboard for the paper toss game at the event stand, to draw people
to it. A standalone tool in `leaderboard/`, not part of the product: no tests, no dependencies,
started locally with one command, its scores kept across restarts.
Spec: the team's chat of 2026-11-21 (each player gets 3 or 5 throws, each one further away,
ranked on a leaderboard; runs on one of our laptops). Look: the FAQ deck (dark navy, quiet cards,
one violet accent, Inter, the wordmark with a violet "AI").
Decisions (owner, 2026-11-21): English UI (the tagline too, as in the deck: "Know what you’re entitled to."); unique nicknames; the scoring below; no ADR, as
it isn't a product service and adds no dependency; as light as possible.
Branch: `phase-99/tossing-leaderboard`, from `main` at `a25d8c1`.

## 99.1 Paper toss leaderboard
Status: done
Depends on: —
Suggested model: sonnet medium

- `leaderboard/server.py`: Python standard library only (`http.server`, `sqlite3`); scores in
  `leaderboard/data/leaderboard.db` (git-ignored by `data/`).
- Rules: 5 throws (`--throws N`), throw k from step k; a hit from step k scores k points. Ties go
  to the furthest hit, then to whoever got there first.
- `/` is the big-screen board (podium, places 4 to 13, refreshes every 2 s, the newest entry
  glows); `/score` the scorekeeper (nickname, tap the hits, save; delete a row, CSV export,
  reset with two confirmations). `--lan` lets a phone on the same network keep score.
- `just leaderboard [--throws N] [--lan] [--port P]`.

Files: `leaderboard/server.py`, `leaderboard/static/{index.html,score.html,style.css}`,
`leaderboard/README.md`, `justfile`.

Done when:
- [x] `just leaderboard` starts it on http://127.0.0.1:8200 with no install step (`just --list`
  shows the recipe; the server runs on the system `python3`, 3.14 here, stdlib only)
- [x] A saved score is ranked by the rules and is still there after a restart (smoke run with
  curl: three TEST entries ranked 10/4 > 9/5 > 8/5, the same after stopping and starting it)
- [x] Bad input is refused: wrong number of throws, an empty or non-text name, hits that aren't
  a list of booleans, a non-object or oversized body (400 each), a body that isn't JSON (415);
  a path outside `static/` gives 404 (smoke run with curl after the review)
- [x] The board looks like the FAQ deck and fits one screen on the stand's 14" or 16" laptop
  (1512×982, 1512×860 windowed, 1728×1117; also 1920×1080), and the scorekeeper fits a 390 px
  phone (headless Chrome screenshots, checked by eye)
- [x] Names reach the page as text only (`textContent`), and the CSV export prefixes a name
  starting with `=`, `+`, `-` or `@` so a spreadsheet doesn't read it as a formula
- [x] A nickname can be on the board only once, regardless of case and spacing: the server
  refuses a clash with 409 and the scorekeeper warns while typing (smoke run with curl: "reindeer
  rita", "  REINDEER   Rita " and "äijä" refused after "Reindeer Rita" and "Äijä")
- [x] Ruff, the Ruff format check and `mypy --strict` pass on `leaderboard/` with the backend's
  config

Notes: no tests by the owner's decision (rule 3 covers `domain/`, `engines/` and `commands/`
only). `just lint test` not run: nothing under `backend/`, `frontend/` or `infra/` changed; the
leaderboard isn't in `just lint`'s scope, so it was linted by hand as above. The Inter font comes
from Google Fonts and falls back to the system font offline. Players' nicknames stay in the local
database; reset the board after the event.
Review (reviewer, 2026-11-21): nothing blocking; the four "should fix" items applied (strict
types for the name and hits, a bounded body, a README warning that `--lan` has no login), and
the nits: `id` as the last sort key, JSON-only posts, the `--lan` IP hint, a message when the
server can't be reached, a README line on changing `--throws` mid-event. The reviewer's smoke
run wrote four rows into the local database; they were gone before the commit.
