"""Phase 6 end to end: Aleksi's benefits and a What if, over HTTP with a signed token.

Aleksi's case file is seeded as `just seed` leaves it (benefits recomputed on his seeding day,
4.10.2026) with D12's reviewed parameters. Benefits: housing allowance and yleistuki paid from
their decisions, toimeentulotuki assessed from his facts, each with its trace; Now shows the
`calculation_differs` findings on the housing allowance letter's two rows (the 6.6 decision) and
none on the yleistuki decision, which reproduces. Then a three-month job from November is
previewed, saved and, once November has come, confirmed: its facts are created (also December,
January and February's income, given back after the job), the recompute job runs and the benefits
follow them. Last, a partner moving in is confirmed the same way. No model is called.

The parameters are shared data, so the story runs inside one transaction that is rolled back,
as the phase 7 flow does. The jobs a command queues are run with the worker's own functions
(`run_jobs(..., benefits=True)`), on a clock the test sets.
"""

import base64
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from typing import Any, Final
from uuid import UUID

import httpx
import pytest
from integration_support import (
    KEY,
    Api,
    SettableClock,
    Steps,
    intake_models,
    run_jobs,
    user_id_of,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk
from corpus_support import seed_rule_parameters
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._benefits import RECOMPUTE_JOB, RECOMPUTE_TASK
from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import Settings
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.statuses import FactStatus
from raindeer.evals.seed import SEED_TIME, load_persona, seed_persona
from raindeer.intake.pipeline import IntakeModels
from raindeer.queries._view import open_view
from raindeer.queries.benefits import BenefitsView
from raindeer.queries.scenarios import ScenarioDetail, ScenarioResultView
from raindeer.storage.memory import InMemoryDocumentStore

SUB: Final = "TEST-phase6-aleksi"
PERSONA: Final = load_persona("aleksi")
OCTOBER, NOVEMBER = date(2026, 10, 1), date(2026, 11, 1)
HA, YT, TT = "housing_allowance", "yleistuki", "toimeentulotuki"
USER, SYSTEM = ActorKind.USER, ActorKind.SYSTEM
INCOME = "income.earned_monthly_gross"


def _cents(euros: int) -> dict[str, Any]:
    return {"cents": euros * 100, "currency": "EUR"}


TAKE_JOB: Final = {
    "type": "take_job",
    "inputs": {
        "gross_monthly_pay": _cents(1600),
        "work_time": "part_time",
        "start_month": NOVEMBER.isoformat(),
        "duration": "three_months",
        "replaces_current_job": True,
    },
}
PARTNER_MOVES_IN: Final = {
    "type": "household_change",
    "inputs": {
        "from_month": NOVEMBER.isoformat(),
        "adults": 2,
        "children": 0,
        "others_income": _cents(2000),
    },
}


@pytest.fixture
async def factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def stub() -> Iterator[JwksStub]:
    with jwks_server(public_jwk(KEY)) as stub:
        yield stub


async def test_aleksis_benefits_and_a_job_and_a_partner_confirmed_over_http(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    stub: JwksStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `create_app` configures logging with cached loggers, which would leave later tests' log
    # capture without them (as in the phase 7 flow).
    monkeypatch.setattr("raindeer.api.app.configure_logging", lambda level: None)
    app = create_app(
        Settings(
            database_url=migrated_database,  # type: ignore[arg-type]
            master_key=base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
            oidc_issuer=ISSUER,
            oidc_jwks_url=stub.url,
        )
    )
    clock = SettableClock()
    clock.value = datetime.combine(PERSONA.seeded_on, SEED_TIME, UTC)
    services = CommandServices(
        session_factory=factory,
        key_provider=app.state.key_provider,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=clock,
        registry=registry,
    )
    async with factory() as session, session.begin():
        await seed_rule_parameters(session)
    # `just seed aleksi`: the seed recomputes the benefits once, last, on his seeding day.
    await seed_persona(services, PERSONA, SUB, benefits=True)
    app.dependency_overrides[get_command_services] = lambda: services
    models = intake_models(())
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            api = Api(client=client, services=services, sub=SUB)
            user_id = await user_id_of(api)
            steps = Steps(api)
            steps.seen = len(await api.events(user_id))

            await _seeded_benefits(api)
            differs = await _calculation_differs_on_now(api)
            scenario_id = await _take_job_saved(api, steps, user_id)
            clock.value = datetime(2026, 11, 2, 9, tzinfo=UTC)
            await _take_job_confirmed(api, steps, user_id, scenario_id, models)
            # Recomputed, the letter's rows still differ: the same findings, none raised twice.
            assert [f["id"] for f in await _differs_findings(api)] == differs
            await _partner_moves_in(api, steps, user_id, models)
    finally:
        await models.llm.aclose()


async def _benefits(api: Api) -> dict[str, dict[str, Any]]:
    view = BenefitsView.model_validate(await api.get("/v1/benefits"))
    items = {item.benefit_code.value: item.model_dump(mode="json") for item in view.benefits}
    assert set(items) == {HA, YT, TT}
    return items


def _amount(item: dict[str, Any]) -> int | None:
    amount = item["amount_monthly"]
    return None if amount is None else int(amount["value"]["cents"])


def _sources(item: dict[str, Any]) -> set[str]:
    """Every fact and decision id the benefit's trace read."""
    return {
        source["id"]
        for step in item["trace"]["steps"]
        for value in step["inputs"]
        for source in value["sources"]
    }


def _step_cents(item: dict[str, Any], code: str) -> int:
    """A money step's result in the benefit's trace."""
    (step,) = [s for s in item["trace"]["steps"] if s["code"] == code]
    return int(step["result"]["value"]["value"]["cents"])


async def _seeded_benefits(api: Api) -> None:
    """Housing allowance and yleistuki paid from their decisions, toimeentulotuki assessed
    from his facts; each with its trace for October."""
    items = await _benefits(api)

    assert {code: (i["status"], _amount(i)) for code, i in items.items()} == {
        HA: ("paid", 41_200),
        # 37,21 EUR a day x 21,5 (D14).
        YT: ("paid", 80_002),
        # Estimated from his facts: 0 EUR, so not relevant (6.6's notes).
        TT: ("not_relevant", None),
    }
    # ADR-0028: the housing allowance is the decision's amount (document); yleistuki's is the
    # decision's daily amount x 21,5, which the rules calculate.
    assert items[HA]["amount_monthly"]["provenance"] == "document"
    assert items[YT]["amount_monthly"]["provenance"] == "calculated"
    for code, item in items.items():
        trace = item["trace"]
        assert trace is not None and trace["steps"], code
        assert (trace["month"], trace["reason"], item["missing"]) == ("2026-10-01", None, []), code
        assert _sources(item), code
    assert any(s["code"] == "toimeentulotuki.net_income" for s in items[TT]["trace"]["steps"])
    # The letter's later row is the latest: 412 EUR against the rules' 0 on 1 650 EUR.
    reproduction = items[HA]["reproduction"]
    assert (reproduction["month"], reproduction["differs"]) == ("2026-09-01", True)
    assert items[YT]["reproduction"]["differs"] is False


async def _differs_findings(api: Api) -> list[dict[str, Any]]:
    now = await api.get("/v1/now")
    found = [f for f in now["findings"] if f["kind"] == "calculation_differs"]
    return sorted(found, key=lambda finding: finding["payload"]["month"])


async def _calculation_differs_on_now(api: Api) -> list[str]:
    """One finding per differing housing allowance row; none for yleistuki (37,21 a day)."""
    findings = await _differs_findings(api)
    differs = [f["payload"] for f in findings]
    assert [
        (
            p["benefit_code"],
            p["month"],
            p["decision_amount"]["cents"],
            p["calculated_amount"]["cents"],
            p["per_day"],
        )
        for p in differs
    ] == [
        (HA, "2026-08-01", 45_500, 26_250, False),
        (HA, "2026-09-01", 41_200, 0, False),
    ]
    items = await _benefits(api)
    assert differs[1]["decision"] == items[HA]["reproduction"]["decision"]
    # Both rows are of the one housing allowance letter, each its own period.
    rows = [await api.get(f"/v1/decisions/{d['decision']['id']}") for d in differs]
    assert {(r["benefit"], r["document_id"]) for r in rows} == {
        (HA, items[HA]["latest_decision"]["document_id"])
    }
    assert [r["period"]["value"]["start"] for r in rows] == ["2026-08-01", "2026-09-01"]
    return [f["id"] for f in findings]


async def _take_job_saved(api: Api, steps: Steps, user_id: UUID) -> str:
    """Previewed (nothing stored) and saved in October; refused until November has come."""
    preview = await api.client.post("/v1/scenarios/preview", json=TAKE_JOB, headers=api.headers)
    assert preview.status_code == 200, preview.text
    shown = ScenarioResultView.model_validate(preview.json())
    assert (shown.current_month, len(shown.months)) == (OCTOBER, 6)
    assert [m.month.isoformat()[:7] for m in shown.months] == [
        "2026-10",
        "2026-11",
        "2026-12",
        "2027-01",
        "2027-02",
        "2027-03",
    ]
    by_key = {change.fact_key: change for change in shown.changes}
    assert set(by_key) == {INCOME, "situation.main"}
    job = by_key[INCOME]
    assert (job.first_month, job.months, job.restore_month) == (NOVEMBER, 3, date(2027, 2, 1))
    assert {b.benefit.value for b in shown.months[1].benefits} == {HA, YT, TT}
    assert len(shown.traces) == 3
    await steps.expect(user_id)

    saved = await api.command("save_scenario", TAKE_JOB)

    (ref,) = saved["objects"]
    await steps.expect(user_id, ("save_scenario", USER, str(user_id)))
    detail = ScenarioDetail.model_validate(await api.get(f"/v1/scenarios/{ref['id']}"))
    assert (detail.status, detail.result) == ("saved", shown)
    # The main situation changes in November: confirmed once it has started (6.11).
    early = await _confirm(api, ref["id"])
    assert (early.status_code, early.json()) == (409, {"detail": "not_started"})
    await steps.expect(user_id)
    return str(ref["id"])


async def _confirm(api: Api, scenario_id: str) -> httpx.Response:
    """`confirm_life_event`, its status code kept: a refusal is part of the story."""
    headers = {**api.headers, "Idempotency-Key": str(new_id())}
    body = {"scenario_id": scenario_id}
    return await api.client.post("/v1/commands/confirm_life_event", json=body, headers=headers)


async def _facts(api: Api, user_id: UUID) -> list[Fact]:
    async with open_view(api.services, user_id) as ctx:
        return await ctx.repo(FactRepository).list()


def _created(confirmed: httpx.Response, facts: list[Fact]) -> list[Fact]:
    ids = {
        UUID(o["id"])
        for o in confirmed.json()["objects"]
        if o["type"] == "fact" and o["status"] == "confirmed"
    }
    return sorted(
        (f for f in facts if f.id in ids), key=lambda f: (f.key, f.valid_from or date.min)
    )


async def _take_job_confirmed(
    api: Api, steps: Steps, user_id: UUID, scenario_id: str, models: IntakeModels
) -> None:
    """In November: the job's facts, the recomputation, and the benefits reading them."""
    confirmed = await _confirm(api, scenario_id)

    assert confirmed.status_code == 200, confirmed.text
    created = _created(confirmed, await _facts(api, user_id))
    income = [(f.valid_from, f.value.model_dump(mode="json")) for f in created if f.key == INCOME]
    assert [month for month, _ in income] == [
        NOVEMBER,
        date(2026, 12, 1),
        date(2027, 1, 1),
        # The month after the job gets back the income from before it (6.11).
        date(2027, 2, 1),
    ]
    assert [value["value"]["cents"] for _, value in income[:3]] == [160_000] * 3
    # September's wages, carried forward into the months before the job (D17).
    assert income[3][1]["value"]["cents"] == 81_250
    (situation,) = [f for f in created if f.key == "situation.main"]
    assert situation.value.model_dump(mode="json")["value"] == "part_time_work"
    assert all(f.status is FactStatus.CONFIRMED for f in created)
    assert (await api.get(f"/v1/scenarios/{scenario_id}"))["status"] == "confirmed"
    await steps.expect(user_id, ("confirm_life_event", USER, str(user_id)))

    ran = await run_jobs(api, models, benefits=True)

    assert RECOMPUTE_TASK in ran and set(ran) <= {RECOMPUTE_TASK, CROSSCHECK_TASK}
    commands = [(e.command, e.actor_kind) for e in (await api.events(user_id))[steps.seen :]]
    assert ("recompute_benefits", SYSTEM) in commands
    assert {kind for _, kind in commands} == {SYSTEM}
    steps.seen += len(commands)
    items = await _benefits(api)
    november_job = next(f for f in created if f.key == INCOME and f.valid_from == NOVEMBER)
    for code, item in items.items():
        assert item["trace"]["month"] == "2026-11-01", code
    # The rules read the confirmed job's November income.
    for code in (HA, YT, TT):
        assert str(november_job.id) in _sources(items[code]), code
    # The decisions still pay in November, so their amounts are shown (D14).
    assert {code: (i["status"], _amount(i)) for code, i in items.items()} == {
        HA: ("paid", 41_200),
        YT: ("paid", 80_002),
        TT: ("not_relevant", None),
    }
    # What the rules make of November with the job's 1 600 EUR (no yleistuki payment recorded
    # for the month, 6.11's known limitations):
    # - housing allowance: rent 780 + water 20 capped at Tampere's 447 for one; deductible
    #   0,5 x (1 600 - (667 + 94)) = 419,50; 0,7 x (447 - 419,50) = 19,25, above the 15 minimum;
    assert _step_cents(items[HA], "housing_allowance.payable") == 1_925
    # - yleistuki: 37,21 - 0,5 x 1 600 / 21,5 (37,21) = 0 a day, so 0 a month;
    assert _step_cents(items[YT], "yleistuki.daily") == 0
    assert _step_cents(items[YT], "yleistuki.monthly") == 0
    # - toimeentulotuki: net 1 600 x (1 - 150,31 / 812,50) = 1 304,00, + housing allowance as
    #   paid 412 = 1 716,00 against 578,43 + rent 780 + utilities 25 = 1 383,43: nothing.
    assert _step_cents(items[TT], "toimeentulotuki.net_income") == 130_400
    assert _step_cents(items[TT], "toimeentulotuki.expenses") == 138_343
    assert _step_cents(items[TT], "toimeentulotuki.amount") == 0


async def _partner_moves_in(api: Api, steps: Steps, user_id: UUID, models: IntakeModels) -> None:
    """A household change from this month: confirmed at once, the benefits follow it."""
    saved = await api.command("save_scenario", PARTNER_MOVES_IN)
    (ref,) = saved["objects"]

    confirmed = await _confirm(api, ref["id"])

    assert confirmed.status_code == 200, confirmed.text
    created = _created(confirmed, await _facts(api, user_id))
    assert {f.key: f.value.model_dump(mode="json")["value"] for f in created} == {
        "household.adults": 2,
        "household.children": 0,
        "household.others_income_monthly_gross": {"cents": 200_000, "currency": "EUR"},
    }
    await steps.expect(
        user_id,
        ("save_scenario", USER, str(user_id)),
        ("confirm_life_event", USER, str(user_id)),
    )
    ran = await run_jobs(api, models, benefits=True)
    assert RECOMPUTE_TASK in ran
    events = (await api.events(user_id))[steps.seen :]
    assert [(e.command, e.actor_kind, e.actor_id) for e in events] == [
        ("recompute_benefits", SYSTEM, RECOMPUTE_JOB)
    ]
    items = await _benefits(api)
    adults = next(f for f in created if f.key == "household.adults")
    for code in (HA, TT):
        assert str(adults.id) in _sources(items[code]), code
