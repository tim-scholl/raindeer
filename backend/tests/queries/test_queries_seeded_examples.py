"""The Aleksi examples in `docs/api/examples/` are the seed's, read again (task 9.3).

`decision-seeded.json`, `now-seeded.json` and `now-tracked.json` were recorded by hand and drifted
from the seed once (the found deadline became an appeal; STATUS, "From 10.7"). This test seeds
Aleksi (`just seed aleksi`'s `seed_persona`), reads the views at the demo clock (2026-10-05T09:00
+03:00, ADR-0027) and compares them with the files, ids aside: every uuid is replaced by the order
it first appears in. The shape and the values in the files stay what the API serves.

Rewrite them with `WRITE_EXAMPLES=1 uv run pytest tests/queries/test_queries_seeded_examples.py`;
the ids in the files are then this run's.
"""

import json
import os
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from query_support import FixedClock

from raindeer.commands._framework import CommandServices
from raindeer.domain.ids import new_id
from raindeer.evals.seed import load_persona, seed_persona

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
DEMO_NOW = datetime.fromisoformat("2026-10-05T09:00:00+03:00")
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _without_ids(body: Any) -> Any:
    """`body` with each uuid replaced by `id-N`, N by first appearance."""
    seen: dict[str, str] = {}
    text = UUID_TEXT.sub(
        lambda m: seen.setdefault(m.group(), f"id-{len(seen)}"), json.dumps(body, sort_keys=False)
    )
    return json.loads(text)


def _check(name: str, body: Any) -> None:
    path = EXAMPLES / name
    if os.environ.get("WRITE_EXAMPLES"):
        path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert _without_ids(body) == _without_ids(json.loads(path.read_text(encoding="utf-8"))), (
        f"{name} differs from the seed: rewrite it with WRITE_EXAMPLES=1"
    )


async def test_the_aleksi_examples_are_what_the_seed_serves(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    clock: FixedClock,
) -> None:
    sign_in(await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}"))
    clock.value = DEMO_NOW

    seeded = (await client.get("/v1/now")).json()
    _check("now-seeded.json", seeded)

    # The found deadline stays proposed (the persona's `untracked_deadlines`), so it shows as a
    # finding; the decision it comes from is September's housing allowance row.
    found = next(f["payload"] for f in seeded["findings"] if f["kind"] == "deadline_found")
    decision = (await client.get(f"/v1/decisions/{found['source_decision']['id']}")).json()
    _check("decision-seeded.json", decision)

    tracked = await client.post(
        "/v1/commands/track_deadline",
        json={"deadline_id": found["deadline"]["id"]},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert tracked.status_code == 200
    _check("now-tracked.json", (await client.get("/v1/now")).json())
