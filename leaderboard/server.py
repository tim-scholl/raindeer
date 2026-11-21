"""rAIndeer paper toss leaderboard: a standalone tool for the event stand, not part of the product.

Standard library only. Run `just leaderboard` or `python3 leaderboard/server.py`, then open
http://127.0.0.1:8200 (the big-screen board) and http://127.0.0.1:8200/score (the scorekeeper).
Scores live in leaderboard/data/leaderboard.db (git-ignored), so they survive a restart.

There are two separate boards, one for 3 throws and one for 5; each player picks one. A row's
board is the length of its hits, so the table needs no extra column.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sqlite3
import time
from contextlib import closing, suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
DB_PATH = HERE / "data" / "leaderboard.db"
MAX_NAME = 24
BOARDS = (3, 5)  # throws per player on each board


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                hits TEXT NOT NULL,      -- one '1' or '0' per throw; its length is the board
                score INTEGER NOT NULL,  -- a hit from spot k scores k points
                furthest INTEGER NOT NULL,
                created_at REAL NOT NULL
            )"""
        )


def nickname_key(name: str) -> str:
    """Nicknames are unique on a board regardless of case and spacing: "Rita" and " rita " clash."""
    return " ".join(name.split()).casefold()


def ranked(throws: int) -> list[dict[str, object]]:
    """One board, best score first; ties go to the furthest hit, then to whoever was first."""
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM players WHERE length(hits) = ?"
            " ORDER BY score DESC, furthest DESC, created_at ASC, id ASC",
            (throws,),
        ).fetchall()
    return [
        {
            "rank": i,
            "id": r["id"],
            "name": r["name"],
            "hits": [c == "1" for c in r["hits"]],
            "score": r["score"],
            "furthest": r["furthest"],
            "created_at": r["created_at"],
        }
        for i, r in enumerate(rows, start=1)
    ]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, directory=str(STATIC), **kwargs)  # type: ignore[arg-type]

    def log_message(self, format: str, *args: object) -> None:
        pass  # the board polls every two seconds; keep the terminal quiet

    def send_json(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def board(self, default: int | None = None) -> int | None:
        """The board named by `?throws=3` or `?throws=5`; `default` if missing, None if unknown."""
        values = parse_qs(urlsplit(self.path).query).get("throws")
        if values is None:
            return default
        return {str(n): n for n in BOARDS}.get(values[0])

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/config":
            self.send_json(200, {"boards": list(BOARDS)})
        elif path in ("/api/scores", "/api/scores.csv"):
            throws = self.board(default=BOARDS[-1])  # a page from before the two boards sends none
            if throws is None:
                self.send_json(400, {"error": f"pick a board: ?throws={BOARDS[0]} or {BOARDS[1]}"})
            elif path == "/api/scores":
                self.send_json(200, ranked(throws))
            else:
                self.send_csv(throws)
        else:
            if path == "/score":
                self.path = "/score.html"
            super().do_GET()

    def send_csv(self, throws: int) -> None:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["rank", "name", "score", "furthest_hit", "hits", "time"])
        for p in ranked(throws):
            hits = "".join("x" if h else "-" for h in p["hits"])  # type: ignore[attr-defined]
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["created_at"]))  # type: ignore[arg-type]
            name = str(p["name"])
            if name[:1] in ("=", "+", "-", "@"):
                name = "'" + name  # keep spreadsheets from reading a nickname as a formula
            writer.writerow([p["rank"], name, p["score"], p["furthest"], hits, when])
        data = out.getvalue().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header(
            "Content-Disposition", f'attachment; filename="leaderboard-{throws}-throws.csv"'
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        if self.path != "/api/scores":
            self.send_json(404, {"error": "not found"})
            return
        # JSON only: a plain form or text/plain post from another page can't add scores.
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            self.send_json(415, {"error": "send JSON"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("body length")
            body = json.loads(self.rfile.read(length))
        except ValueError:
            self.send_json(400, {"error": "bad request"})
            return
        raw_name = body.get("name") if isinstance(body, dict) else None
        hits = body.get("hits") if isinstance(body, dict) else None
        if not isinstance(raw_name, str) or not isinstance(hits, list):
            self.send_json(400, {"error": "bad request"})
            return
        name = " ".join(raw_name.split())[:MAX_NAME].strip()
        if not name or len(hits) not in BOARDS or not all(isinstance(h, bool) for h in hits):
            self.send_json(400, {"error": f"a name and {BOARDS[0]} or {BOARDS[1]} throws"})
            return
        throws = len(hits)
        score = sum(k for k, hit in enumerate(hits, start=1) if hit)
        furthest = max((k for k, hit in enumerate(hits, start=1) if hit), default=0)
        with closing(connect()) as conn, conn:
            # One save at a time, so the same nickname can't slip onto a board twice.
            conn.execute("BEGIN IMMEDIATE")
            taken = {
                nickname_key(r[0])
                for r in conn.execute("SELECT name FROM players WHERE length(hits) = ?", (throws,))
            }
            cur = None
            if nickname_key(name) not in taken:
                cur = conn.execute(
                    "INSERT INTO players (name, hits, score, furthest, created_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (name, "".join("1" if h else "0" for h in hits), score, furthest, time.time()),
                )
        if cur is None:
            self.send_json(
                409,
                {
                    "error": f"“{name}” is already on the {throws}-throw board,"
                    " pick another nickname"
                },
            )
            return
        entry = next((p for p in ranked(throws) if p["id"] == cur.lastrowid), {"name": name})
        self.send_json(201, entry)

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/scores":
            throws = self.board()  # a reset clears one board, never both at once
            if throws is None:
                self.send_json(400, {"error": f"pick a board: ?throws={BOARDS[0]} or {BOARDS[1]}"})
                return
            with closing(connect()) as conn, conn:
                conn.execute("DELETE FROM players WHERE length(hits) = ?", (throws,))
        elif path.startswith("/api/scores/") and re.fullmatch(r"[0-9]+", path.rsplit("/", 1)[1]):
            with closing(connect()) as conn, conn:
                conn.execute("DELETE FROM players WHERE id = ?", (int(path.rsplit("/", 1)[1]),))
        else:
            self.send_json(404, {"error": "not found"})
            return
        self.send_json(200, {"ok": True})


def main() -> None:
    parser = argparse.ArgumentParser(description="rAIndeer paper toss leaderboard")
    parser.add_argument("--port", type=int, default=8200)
    parser.add_argument(
        "--lan", action="store_true", help="listen on all interfaces, to score from a phone"
    )
    args = parser.parse_args()
    init_db()
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server = ThreadingHTTPServer((host, args.port), Handler)
    print(
        f"Leaderboard: http://127.0.0.1:{args.port}   Scorekeeper: http://127.0.0.1:{args.port}/score"
    )
    if args.lan:
        print(
            "From a phone: use this laptop's IP address (`ipconfig getifaddr en0`) for 127.0.0.1."
        )
    print(f"Boards: {BOARDS[0]} and {BOARDS[1]} throws. Data: {DB_PATH}. Ctrl+C to stop.")
    with suppress(KeyboardInterrupt):
        server.serve_forever()


if __name__ == "__main__":
    main()
