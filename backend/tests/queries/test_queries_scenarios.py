"""The scenario views over HTTP (ADR-0029, task 6.11): for each type, a preview (nothing stored,
no event), `save_scenario`, the list and the detail with the result as saved, `confirm_life_event`
creating the facts, the benefits recomputed from them, and a second confirm refused. The fixed
clock is 29.9.2026: the current month is September 2026. TEST values, synthetic households.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import FixedClock, Seeder, register
from sqlalchemy import text

from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import FactRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue
from raindeer.queries._view import open_view
from raindeer.queries.scenarios import ScenarioDetail, ScenarioResultView, ScenariosView
from raindeer.scenarios.catalog import scenario_specs
from raindeer.worker.tasks import run_recompute_benefits

SEPTEMBER = date(2026, 9, 1)


def _cents(euros: int) -> dict[str, Any]:
    return {"cents": euros * 100, "currency": "EUR"}


# Each type with inputs starting this month, and the fact keys confirming it creates.
TYPES: dict[str, tuple[dict[str, Any], set[str]]] = {
    "take_job": (
        {
            "gross_monthly_pay": _cents(1600),
            "work_time": "part_time",
            "start_month": "2026-09-01",
            "duration": "three_months",
            "replaces_current_job": True,
        },
        {"income.earned_monthly_gross", "situation.main"},
    ),
    "job_ends": (
        {"last_pay_month": "2026-09-01"},
        {"income.earned_monthly_gross", "situation.main"},
    ),
    "move_or_rent_change": (
        {
            "moves": True,
            "from_month": "2026-09-01",
            "rent": _cents(950),
            "utilities": _cents(0),
            "municipality": "091",
        },
        {"housing.rent_monthly", "housing.utilities_monthly", "housing.municipality"},
    ),
    "household_change": (
        {"from_month": "2026-09-01", "adults": 1, "children": 1, "others_income": _cents(0)},
        {"household.adults", "household.children", "household.others_income_monthly_gross"},
    ),
}


async def _home(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    """One adult renting in Tampere for 780 EUR with 25 EUR utilities, unemployed, with 800 EUR
    of September wages; D12's reviewed parameters."""
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    user_id = await register(services)
    seed = Seeder(services, user_id)
    for key, value in {
        "household.adults": IntegerValue(value=1),
        "household.children": IntegerValue(value=0),
        "housing.rent_monthly": MoneyValue(value=Money(cents=78_000)),
        "housing.utilities_monthly": MoneyValue(value=Money(cents=2_500)),
        "housing.municipality": CodeValue(value="837"),
        "situation.main": CodeValue(value="unemployed"),
    }.items():
        await seed.fact(key=key, value=value)
    await seed.fact(
        key="income.earned_monthly_gross",
        value=MoneyValue(value=Money(cents=80_000)),
        valid_from=SEPTEMBER,
        valid_to=date(2026, 9, 30),
    )
    sign_in(user_id)
    return user_id


async def _command(client: httpx.AsyncClient, name: str, body: dict[str, Any]) -> httpx.Response:
    return await client.post(
        f"/v1/commands/{name}", json=body, headers={"Idempotency-Key": str(new_id())}
    )


async def _events(services: CommandServices, user_id: UUID) -> int:
    async with services.session_factory() as session:
        rows = await session.execute(
            text("SELECT count(*) FROM events WHERE user_id = :id"), {"id": user_id}
        )
        return int(rows.scalar_one())


async def _facts(services: CommandServices, user_id: UUID) -> list[Fact]:
    async with open_view(services, user_id) as ctx:
        return await ctx.repo(FactRepository).list()


@pytest.mark.parametrize("type", sorted(TYPES))
async def test_preview_save_list_detail_and_confirm_each_type(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    clock: FixedClock,
    type: str,
) -> None:
    user_id = await _home(services, sign_in)
    inputs, keys = TYPES[type]
    request = {"type": type, "inputs": inputs}
    events = await _events(services, user_id)

    preview = await client.post("/v1/scenarios/preview", json=request)

    assert preview.status_code == 200, preview.text
    shown = ScenarioResultView.model_validate(preview.json())
    assert (shown.type, shown.current_month, len(shown.months)) == (type, SEPTEMBER, 6)
    assert {c.fact_key for c in shown.changes} == keys
    assert len(shown.traces) == 3
    # A preview stores nothing and writes no event.
    assert await _events(services, user_id) == events
    assert (await client.get("/v1/scenarios")).json() == {"scenarios": []}

    saved = await _command(client, "save_scenario", request)

    assert saved.status_code == 200, saved.text
    (ref,) = saved.json()["objects"]
    listed = ScenariosView.model_validate((await client.get("/v1/scenarios")).json())
    (item,) = listed.scenarios
    assert (str(item.id), item.type, item.status) == (ref["id"], type, "saved")
    assert (await client.get("/v1/scenarios")).json()["scenarios"][0]["inputs"] == inputs
    assert item.total_difference == shown.total_difference
    detail = ScenarioDetail.model_validate((await client.get(f"/v1/scenarios/{ref['id']}")).json())
    # The saved result is what the preview showed, on the same clock and case file.
    assert detail.result == shown
    assert detail.computed_at == item.computed_at

    confirmed = await _command(client, "confirm_life_event", {"scenario_id": ref["id"]})

    if type == "job_ends":
        # Unemployment starts next month: refused until then, confirmed in October.
        assert (confirmed.status_code, confirmed.json()) == (409, {"detail": "not_started"})
        clock.value = datetime(2026, 10, 1, 8, tzinfo=UTC)
        confirmed = await _command(client, "confirm_life_event", {"scenario_id": ref["id"]})
    assert confirmed.status_code == 200, confirmed.text
    assert (await client.get(f"/v1/scenarios/{ref['id']}")).json()["status"] == "confirmed"
    created = [
        f
        for f in await _facts(services, user_id)
        if f.id
        in {
            UUID(o["id"])
            for o in confirmed.json()["objects"]
            if o["type"] == "fact" and o["status"] == "confirmed"
        }
    ]
    assert {f.key for f in created} == keys
    assert all(f.status is FactStatus.CONFIRMED for f in created)
    again = await _command(client, "confirm_life_event", {"scenario_id": ref["id"]})
    assert (again.status_code, again.json()) == (409, {"detail": "invalid_transition"})


@pytest.mark.parametrize("type", sorted(TYPES))
async def test_the_what_changes_sources_come_with_the_wording_in_force_in_the_current_month(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    type: str,
) -> None:
    await _home(services, sign_in)
    inputs, _ = TYPES[type]
    request = {"type": type, "inputs": inputs}

    async def preview() -> ScenarioResultView:
        response = await client.post("/v1/scenarios/preview", json=request)
        assert response.status_code == 200, response.text
        return ScenarioResultView.model_validate(response.json())

    before = await preview()

    # The spec's items that apply and cite a section, in the spec's order.
    spec = next(s for t, s in scenario_specs().items() if t.value == type)
    expected = [
        (i.code, i.source.statute, i.source.section)
        for i in spec.what_changes
        if i.code in before.what_changes and i.source is not None
    ]
    assert expected
    assert [(s.code, s.statute_id, s.section_key) for s in before.what_changes_sources] == expected
    # No statute is in the test corpus yet: the source is kept, unresolved.
    assert all(s.section_version_id is None for s in before.what_changes_sources)
    async with services.session_factory() as session, session.begin():
        for statute_id, section_key in sorted({(s, k) for _, s, k in expected}):
            await seed_section_version(
                session, statute_id, section_key, valid_from=date(2015, 1, 1)
            )

    after = await preview()

    assert all(s.section_version_id is not None for s in after.what_changes_sources)
    for source in after.what_changes_sources:
        detail = await client.get(f"/v1/corpus/section-versions/{source.section_version_id}")
        assert detail.status_code == 200
        assert (detail.json()["statute_id"], detail.json()["section_key"]) == (
            source.statute_id,
            source.section_key,
        )


async def test_a_result_whose_change_starts_in_a_past_month_is_refused_as_out_of_date(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    clock: FixedClock,
) -> None:
    await _home(services, sign_in)
    inputs, _ = TYPES["household_change"]
    saved = await _command(client, "save_scenario", {"type": "household_change", "inputs": inputs})
    (ref,) = saved.json()["objects"]
    clock.value = datetime(2026, 10, 1, 8, tzinfo=UTC)

    response = await _command(client, "confirm_life_event", {"scenario_id": ref["id"]})

    assert (response.status_code, response.json()) == (409, {"detail": "stale_result"})


async def test_the_benefits_follow_a_confirmed_move(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await _home(services, sign_in)
    inputs, _ = TYPES["move_or_rent_change"]
    saved = await _command(
        client, "save_scenario", {"type": "move_or_rent_change", "inputs": inputs}
    )
    (ref,) = saved.json()["objects"]
    await run_recompute_benefits(services, user_id)
    before = (await client.get("/v1/benefits")).json()["benefits"]

    await _command(client, "confirm_life_event", {"scenario_id": ref["id"]})
    await run_recompute_benefits(services, user_id)

    after = (await client.get("/v1/benefits")).json()["benefits"]
    housing = next(b for b in after if b["benefit_code"] == "housing_allowance")
    rent = next(
        f
        for f in await _facts(services, user_id)
        if f.key == "housing.rent_monthly" and f.status is FactStatus.CONFIRMED
    )
    assert rent.value == MoneyValue(value=Money(cents=95_000))
    assert {"type": "fact", "id": str(rent.id)} in housing["basis"]
    assert after != before


@pytest.mark.parametrize(
    ("inputs", "name"),
    [
        (TYPES["take_job"][0] | {"start_month": "2027-01-01"}, "start_month"),
        (TYPES["take_job"][0] | {"gross_monthly_pay": 1600}, "gross_monthly_pay"),
        (TYPES["take_job"][0] | {"overtime": True}, "overtime"),
    ],
)
async def test_a_preview_refuses_an_input_outside_the_spec_naming_it(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    inputs: dict[str, Any],
    name: str,
) -> None:
    await _home(services, sign_in)

    response = await client.post(
        "/v1/scenarios/preview", json={"type": "take_job", "inputs": inputs}
    )

    assert (response.status_code, response.json()) == (
        422,
        {"detail": [{"loc": ["body", "inputs", name], "type": "scenario_input"}]},
    )


async def test_a_preview_body_of_the_wrong_shape_is_a_422(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _home(services, sign_in)

    response = await client.post(
        "/v1/scenarios/preview", json={"type": "win_the_lottery", "inputs": {}}
    )

    assert response.status_code == 422


async def test_another_users_scenario_is_not_found(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    owner = await register(services)
    scenario = await Seeder(services, owner).scenario()
    sign_in(await register(services))

    assert (await client.get(f"/v1/scenarios/{scenario.id}")).status_code == 404
    assert (await client.get(f"/v1/scenarios/{new_id()}")).status_code == 404
    assert (await client.get("/v1/scenarios")).json() == {"scenarios": []}


async def test_a_stored_result_that_cant_be_read_is_left_out(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    scenario = await Seeder(services, user_id).scenario(results={"note": "TEST result"})
    sign_in(user_id)

    detail = (await client.get(f"/v1/scenarios/{scenario.id}")).json()

    assert (detail["result"], detail["total_difference"]) == (None, None)
