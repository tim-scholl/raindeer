"""`just seed <user>`: Aleksi's story in a dev realm user's case file, up to the first Now view
(ADR-0024).

The API runs in-process on the dev database and storage, called with the user's own token. The
seed answers onboarding, uploads every golden Aleksi PDF on its golden receipt date, runs intake
on the recorded cassettes as the worker would, and reviews each extracted document on the demo
date, confirming what intake read. Every write goes through commands. A case file with documents
or facts is refused before anything is written.
"""

import asyncio
import os
import sys
from datetime import UTC, datetime, time, timedelta, timezone
from typing import Any, Final

import httpx
import jwt

from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.dev.support import (
    Api,
    SettableClock,
    intake_models,
    pdf_rendering,
    review_input,
    run_jobs,
    settable_clock,
    upload_golden,
    user_id_of,
)
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.storage.s3 import S3DocumentStore

# The demo instant (ADR-0024); `just demo-up` sets the same RAINDEER_FIXED_NOW.
DEMO_NOW: Final = datetime(2026, 10, 5, 9, tzinfo=timezone(timedelta(hours=3)))
# Task 3.3 notes: the order Aleksi's documents arrived in, the cross-check story first. The
# register extract in its first design only: the second would read the same incomes again.
ALEKSI_STORY: Final = (
    "aleksi-yleistuki",
    "aleksi-payslip-2026-08",
    "aleksi-housing-allowance-revised",
    "aleksi-payslip-2026-09",
    "aleksi-incomes-register",
)
ALEKSI_OTHERS: Final = (
    "aleksi-rental-agreement",
    "aleksi-dental-invoice",
    "aleksi-employment-services-letter",
    "aleksi-grocery-receipt",
)


def _money(cents: int) -> dict[str, Any]:
    return {"type": "money", "value": {"cents": cents, "currency": "EUR"}}


# The required questions of docs/catalog/onboarding.yaml, as Aleksi's documents describe him: he
# rents alone in Tampere (the rental agreement), on yleistuki and housing allowance.
ONBOARDING: Final = [
    {"key": "household.adults", "value": {"type": "integer", "value": 1}},
    {"key": "household.children", "value": {"type": "integer", "value": 0}},
    {"key": "housing.type", "value": {"type": "code", "value": "rental"}},
    {"key": "housing.rent_monthly", "value": _money(78_000)},
    {"key": "housing.municipality", "value": {"type": "code", "value": "tampere"}},
    {"key": "situation.main", "value": {"type": "code", "value": "unemployed"}},
    {"key": "benefits.receives_yleistuki", "value": {"type": "boolean", "value": True}},
    {"key": "benefits.receives_housing_allowance", "value": {"type": "boolean", "value": True}},
    {"key": "benefits.receives_toimeentulotuki", "value": {"type": "boolean", "value": False}},
]


class SeedRefusedError(Exception):
    """The case file isn't empty; nothing was written."""


async def seed_aleksi(api: Api) -> None:
    """Aleksi's case file for the user `api` acts for. `api.services` must have a settable clock
    and an in-memory job queue: the seed runs the jobs itself."""
    golden = load_golden(GOLDEN_DIR)
    renderings = [pdf_rendering(f"{d}.pdf", golden[d]) for d in (*ALEKSI_STORY, *ALEKSI_OTHERS)]
    clock = settable_clock(api)
    # The first request registers the user, as every endpoint does (ADR-0010).
    await api.get("/v1/me")
    user_id = await user_id_of(api)
    documents = (await api.get("/v1/documents"))["documents"]
    facts = (await api.get("/v1/file"))["facts"]
    if documents or facts:
        raise SeedRefusedError(f"the case file of user {user_id} isn't empty")

    first = min(r.golden.received for r in renderings)
    clock.value = datetime.combine(first, time(9), UTC)
    await api.command("answer_onboarding", {"answers": ONBOARDING})
    uploaded = [(r, await upload_golden(api, r)) for r in renderings]
    await run_jobs(api, intake_models(renderings))

    clock.value = DEMO_NOW
    for rendering, document_id in uploaded:
        if rendering.golden.expected_failure is None:
            detail = await api.get(f"/v1/documents/{document_id}")
            await api.command("review_document", review_input(detail))
            # The review asks for a cross-check when it confirms a decision or an income value.
            await run_jobs(api, intake_models([]))


async def _seed(token: str) -> dict[str, Any]:
    settings = get_settings()
    # Synthetic documents belong only in an instance declared synthetic, as the fixed clock does.
    if not settings.synthetic_data_only:
        raise SeedRefusedError("RAINDEER_SYNTHETIC_DATA_ONLY isn't true for this database")
    app = create_app(settings)
    engine = create_engine(settings)
    document_store = S3DocumentStore.from_settings(settings)
    services = CommandServices(
        session_factory=create_session_factory(engine),
        key_provider=app.state.key_provider,
        document_store=document_store,
        jobs=InMemoryJobQueue(),
        clock=SettableClock(),
    )
    # The app's lifespan would build Procrastinate's queue; the seed runs the jobs itself.
    app.dependency_overrides[get_command_services] = lambda: services
    # The API checks the token on every request; the subject is only read here.
    sub = jwt.decode(token, options={"verify_signature": False})["sub"]
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://seed") as client:
            api = Api(client, services, sub, token=lambda: token)
            await seed_aleksi(api)
            now: dict[str, Any] = await api.get("/v1/now")
            return now
    finally:
        document_store.close()
        await engine.dispose()


def main() -> int:
    """Reads the user's access token from RAINDEER_SEED_TOKEN (`just seed` gets it)."""
    token = os.environ.get("RAINDEER_SEED_TOKEN")
    if not token:
        print("RAINDEER_SEED_TOKEN is not set: run `just seed <user>`", file=sys.stderr)
        return 2
    try:
        # shortcut: one token (300 s); the seed takes seconds on the cassettes. Fetch per request
        # if it ever runs longer.
        now = asyncio.run(_seed(token))
    except SeedRefusedError as error:
        print(f"seed refused: {error}; nothing written", file=sys.stderr)
        return 1
    except Exception:
        # E.g. a stale cassette after a prompt change: what ran before stays written.
        print(
            "seed failed partway; the case file may be partial and a new run is refused: delete "
            "the account (`delete_account`), sign in again and rerun `just seed`",
            file=sys.stderr,
        )
        raise
    findings = sorted(f["kind"] for f in now["findings"])
    print(f"seeded: today {now['today']}, findings {findings}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
