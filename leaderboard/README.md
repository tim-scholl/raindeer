# Paper toss leaderboard

A small rAIndeer-branded leaderboard for the paper toss game at our event stand.
It's not part of the product: no tests, no dependencies, Python's standard library only
(phase 99, `docs/tasks/phase-99.md`).

## Run it

```sh
just leaderboard                 # or: python3 leaderboard/server.py
just leaderboard --throws 3      # 3 throws per player instead of 5
just leaderboard --lan           # also reachable from a phone on the same network
```

- Board for the big screen: http://127.0.0.1:8200 (refreshes itself every two seconds; press F11 for full screen)
- Scorekeeper: http://127.0.0.1:8200/score (with `--lan`, use the laptop's IP address instead of 127.0.0.1)

`--lan` has no login: anyone on the same network can add scores or reset the board. Use it only
on the laptop's own hotspot or another private network, never on the event's shared Wi-Fi.

Scores are saved in `leaderboard/data/leaderboard.db` (SQLite, git-ignored), so they survive a
restart. The scorekeeper can delete a wrong entry, export everything as CSV and reset the board.
To start over by hand, stop the server and delete the `data` folder.

## Rules

Every player gets 5 throws (or `--throws N`), each from one step further back. A hit from step k
scores k points, so 15 points at most with 5 throws. Ties go to the furthest hit, then to whoever
got there first. Each nickname can be on the board once (case and spacing don't count), so a
returning player picks a new one. Pick the number of throws before the first player: restarting with another
`--throws` keeps the earlier scores, which were scored on a different scale.

## Privacy

Ask players for a nickname, not their full name. The database stays on the laptop and never
goes into the repository; reset the board after the event.
