# Paper toss leaderboard

A small rAIndeer-branded leaderboard for the paper toss game at our event stand.
It's not part of the product: no tests, no dependencies, Python's standard library only
(phase 99, `docs/tasks/phase-99.md`).

## Run it

```sh
just leaderboard                 # or: python3 leaderboard/server.py
just leaderboard --lan           # also reachable from a phone on the same network
```

- Board for the big screen: http://127.0.0.1:8200 (refreshes itself every two seconds; Ctrl+Cmd+F
  for full screen). Switch between the 3- and 5-throw board with the buttons at the top right or
  the 3 and 5 keys; `/?throws=3` opens the 3-throw board directly.
- Scorekeeper: http://127.0.0.1:8200/score (with `--lan`, use the laptop's IP address instead of 127.0.0.1)

`--lan` has no login: anyone on the same network can add scores or reset the board. Use it only
on the laptop's own hotspot or another private network, never on the event's shared Wi-Fi.

Scores are saved in `leaderboard/data/leaderboard.db` (SQLite, git-ignored), so they survive a
restart. The scorekeeper can delete a wrong entry, and export or reset each board on its own.
To start over by hand, stop the server and delete the `data` folder.

## Rules

There are two separate boards: 3 throws and 5 throws. Each player picks one; the scorekeeper
picks it for them before entering the throws. Each throw is from one step further back, and a hit
from step k scores k points: 6 at most on the 3-throw board, 15 on the 5-throw board. Ties go to
the furthest hit, then to whoever got there first. A nickname can be on each board once (case and
spacing don't count), so the same player can try both boards.

## Privacy

Ask players for a nickname, not their full name. The database stays on the laptop and never
goes into the repository; reset both boards after the event.
