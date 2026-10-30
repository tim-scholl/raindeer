"""`just seed` (ADR-0024): Aleksi's case file up to the first Now view, and a second run refused
without a write. The CLI around it needs the dev realm and storage; this runs the same seed over
the integration app."""

import pytest

from raindeer.dev.seed import DEMO_NOW, SeedRefusedError, seed_aleksi
from raindeer.dev.support import Api, user_id_of


async def test_the_seed_leaves_aleksis_first_now_view_and_refuses_a_second_run(
    api: Api,
) -> None:
    await seed_aleksi(api)

    now = await api.get("/v1/now")
    assert now["today"] == DEMO_NOW.date().isoformat() == "2026-10-05"
    assert sorted(f["kind"] for f in now["findings"]) == ["deadline_found", "income_mismatch"]
    (deadline,) = [f["payload"] for f in now["findings"] if f["kind"] == "deadline_found"]
    assert deadline["due_date"] == "2026-10-23"
    documents = (await api.get("/v1/documents"))["documents"]
    assert len(documents) == 9
    assert {d["status"] for d in documents} == {"reviewed", "failed"}
    assert (await api.get("/v1/me"))["onboarding"]["missing_required"] == []

    user_id = await user_id_of(api)
    events = await api.events(user_id)
    with pytest.raises(SeedRefusedError):
        await seed_aleksi(api)
    assert await api.events(user_id) == events
