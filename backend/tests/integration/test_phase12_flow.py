"""Phase 12 end to end: Iida's study grant income limit over HTTP with a signed token.

Iida's file is seeded as the demo leaves it: her persona's file (`just seed iida`, benefits
recomputed on her seeding day), then the months of study grant of D13 recorded on the demo clock's
day, 5.10.2026 (`seed_study_aid`, as `just demo` and `just demo-reset` run it). Her persona file
alone has no aid months: no figures and no finding, which is what the agents' eval seeds.

With the aid recorded, `GET /v1/study-aid` gives task 12.1's Iida case (counted so far 18 400,00,
October to December estimated at 3 000,00, projected 27 400,00 against a limit of 22 364, excess
5 036,00, three months recovered = 1 855,60, three months to give up, the limit after 29 075), Now
has the one `income_limit_at_risk` finding with its Track and Dismiss actions on the proposed
deadline due 30.4.2027, and tracking it clears the card and puts the deadline under Coming up. A
preview with a lower autumn pay shows another answer and writes nothing. Aleksi's file, a
non-student's, is untouched by all of it.

No model is called. The parameters are shared data, so the story runs inside one transaction that
is rolled back, as the phase 6 flow does.
"""

import base64
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from typing import Any, Final
from uuid import UUID

import httpx
import pytest
from integration_support import KEY, Api, SettableClock, user_id_of
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk
from corpus_support import seed_rule_parameters
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.config import Settings
from raindeer.db.repositories import DeadlineRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import DeadlineKind, Locale
from raindeer.domain.statuses import DeadlineStatus
from raindeer.domain.values import Money
from raindeer.evals.seed import (
    SEED_TIME,
    load_persona,
    load_study_aid,
    seed_persona,
    seed_study_aid,
)
from raindeer.evals.what_if.chat_cases import case_rows
from raindeer.queries._view import Sourced, open_view
from raindeer.queries.study_aid import StudyAidView
from raindeer.storage.memory import InMemoryDocumentStore
from raindeer.worker.tasks import run_recompute_benefits

SUB: Final = "TEST-phase12-iida"
OTHER_SUB: Final = "TEST-phase12-aleksi"
PERSONA: Final = load_persona("iida")
AID: Final = load_study_aid("iida")
DEMO_CLOCK: Final = datetime.combine(AID.recorded_on, SEED_TIME, UTC)
AT_RISK: Final = "income_limit_at_risk"
RETURN_BY: Final = date(2027, 4, 30)
USER, SYSTEM = ActorKind.USER, ActorKind.SYSTEM


def _cents(amount: Money | Sourced[Money]) -> int:
    """The cents of a `Money` or of a `Sourced[Money]`."""
    return amount.cents if isinstance(amount, Money) else amount.value.cents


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


def test_the_study_aid_file_is_the_demos_months_of_d13() -> None:
    assert AID.persona == PERSONA.persona == "iida"
    assert AID.year == 2026
    assert _cents(AID.amount) == 57_538
    assert [m.month for m in AID.months] == [1, 2, 3, 4, 9, 10, 11, 12]
    assert {m.year for m in AID.months} == {2026}
    # Recorded after her file was seeded.
    assert AID.recorded_on >= PERSONA.seeded_on
    # The test seeds the persona's own locale (Finnish), not the English the demo's users get.
    assert PERSONA.locale is Locale.FI


async def test_iidas_study_grant_limit_and_the_return_deadline_over_http(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    stub: JwksStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `create_app` configures logging with cached loggers, which would leave later tests' log
    # capture without them (as in the phase 6 flow).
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
    clock.value = DEMO_CLOCK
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
    app.dependency_overrides[get_command_services] = lambda: services

    # A non-student's file first: seeded as `just seed aleksi` leaves it.
    other_persona = load_persona("aleksi")
    other_id = await seed_persona(services, other_persona, OTHER_SUB, benefits=True)
    other_rows = await case_rows(services, other_id)

    iida_id = await seed_persona(services, PERSONA, SUB, benefits=True)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        iida = Api(client=client, services=services, sub=SUB)
        aleksi = Api(client=client, services=services, sub=OTHER_SUB)

        await _persona_file_alone_has_no_figures(iida)
        persona_rows = await case_rows(services, iida_id)

        assert await seed_study_aid(services, AID, SUB) == iida_id
        await _numbers_at_the_demo_clock(iida)
        deadline_id = await _the_one_finding_on_now(iida)
        await _the_proposed_deadline(services, iida_id, deadline_id)
        await _a_preview_with_lower_autumn_pay(iida, services, iida_id)
        await _tracking_the_deadline(iida, services, iida_id, deadline_id)

        # The seed's second step changed her file (the aid months it recorded); which rows is
        # the command tests' concern.
        assert await case_rows(services, iida_id) != persona_rows
        await _a_non_students_file_is_untouched(aleksi, services, other_id, other_rows)


async def _persona_file_alone_has_no_figures(api: Api) -> None:
    """R2: `seed_persona` leaves Iida without aid months, as the agents' eval seeds her."""
    view = StudyAidView.model_validate(await api.get("/v1/study-aid"))
    assert (view.applies, view.reason.value if view.reason else None) == (True, "no_aid_months")
    assert view.result is not None and view.result.aid_months == 0
    assert _kinds(await api.get("/v1/now")) == []


def _kinds(now: dict[str, Any]) -> list[str]:
    return [f["kind"] for f in now["findings"] if f["kind"] == AT_RISK]


async def _numbers_at_the_demo_clock(api: Api) -> None:
    """Task 12.1's `iida` case, through `GET /v1/study-aid`."""
    view = StudyAidView.model_validate(await api.get("/v1/study-aid"))
    assert (view.today, view.year, view.applies, view.reason) == (
        date(2026, 10, 5),
        2026,
        True,
        None,
    )
    assert view.return_by == RETURN_BY
    result = view.result
    assert result is not None and result.give_up is not None and result.recovery is not None
    assert result.aid_months == 8
    assert result.provenance.value == "estimated"
    assert _cents(result.counted_so_far) == 1_840_000
    assert result.estimate is not None and _cents(result.estimate) == 300_000
    assert _cents(result.projection) == 2_740_000
    assert result.limit is not None and _cents(result.limit) == 2_236_400
    assert result.tolerance is not None and _cents(result.tolerance) == 37_400
    assert result.headroom is not None and _cents(result.headroom) == 433_800
    assert result.excess is not None and _cents(result.excess) == 503_600
    # Three months recovered, latest first: 3 x 575,38 + 7,5 % = 1 726,14 + 129,46.
    assert result.recovery.months == [date(2026, 12, 1), date(2026, 11, 1), date(2026, 10, 1)]
    assert _cents(result.recovery.aid) == 172_614
    assert _cents(result.recovery.surcharge) == 12_946
    assert _cents(result.recovery.total) == 185_560
    # The planned months are cancelled, the latest paid one returned.
    assert [(m.month, m.action.value) for m in result.give_up.months] == [
        (date(2026, 12, 1), "cancel"),
        (date(2026, 11, 1), "cancel"),
        (date(2026, 10, 1), "return"),
    ]
    assert _cents(result.give_up.aid) == 172_614
    assert _cents(result.give_up.limit_after) == 2_907_500
    months = {m.month.isoformat()[:7]: m for m in result.months}
    assert [m for m, row in months.items() if row.earned_basis.value == "estimated"] == [
        "2026-10",
        "2026-11",
        "2026-12",
    ]
    assert [
        m for m, row in months.items() if row.aid_status and row.aid_status.value == "paid"
    ] == [
        "2026-01",
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-09",
        "2026-10",
    ]
    assert result.trace.reason is None and result.trace.steps


async def _the_one_finding_on_now(api: Api) -> str:
    now = await api.get("/v1/now")
    (card,) = [f for f in now["findings"] if f["kind"] == AT_RISK]
    assert card["severity"] == "attention"
    payload = card["payload"]
    assert (payload["year"], payload["return_by"]) == (2026, RETURN_BY.isoformat())
    assert [
        payload[k]["cents"] for k in ("counted_total", "limit", "excess", "recovery_total")
    ] == [
        2_740_000,
        2_236_400,
        503_600,
        185_560,
    ]
    assert payload["recovered_months"] == ["2026-12-01", "2026-11-01", "2026-10-01"]
    assert [(m["month"], m["action"]) for m in payload["give_up"]] == [
        ("2026-12-01", "cancel"),
        ("2026-11-01", "cancel"),
        ("2026-10-01", "return"),
    ]
    assert payload["provenance"] == "estimated"
    # The buttons act on the proposed deadline the finding points to.
    assert card["actions"] == ["track_deadline", "dismiss_deadline"]
    assert card["actions_on"] == payload["deadline"]
    assert card["actions_on"]["type"] == "deadline"
    deadline_id = str(payload["deadline"]["id"])
    # A second recomputation raises nothing twice.
    await _recompute(api)
    assert len([f for f in (await api.get("/v1/now"))["findings"] if f["kind"] == AT_RISK]) == 1
    return deadline_id


async def _recompute(api: Api) -> None:
    await run_recompute_benefits(api.services, await user_id_of(api))


async def _the_proposed_deadline(
    services: CommandServices, user_id: UUID, deadline_id: str
) -> None:
    deadline = await _deadline(services, user_id, deadline_id)
    assert (deadline.kind, deadline.due_date, deadline.status) == (
        DeadlineKind.OTHER,
        RETURN_BY,
        DeadlineStatus.PROPOSED,
    )
    assert deadline.rule_id == "study_aid.voluntary_return"
    assert deadline.rule_inputs["aid_year"] == 2026
    assert deadline.rule_inputs["assumptions"] == []
    assert deadline.source_decision_id is None


async def _deadline(services: CommandServices, user_id: UUID, deadline_id: str) -> Any:
    async with open_view(services, user_id) as view:
        (found,) = [
            d for d in await view.repo(DeadlineRepository).list() if str(d.id) == deadline_id
        ]
    return found


async def _a_preview_with_lower_autumn_pay(
    api: Api, services: CommandServices, user_id: UUID
) -> None:
    """1 500,00 a month for October to December (task 12.1's `iida-preview-lower-autumn-pay`):
    one month recovered, stored nowhere and with no event."""
    rows, events = await case_rows(services, user_id), len(await api.events(user_id))
    response = await api.client.post(
        "/v1/study-aid/preview",
        json={"expected_earned": {"cents": 150_000, "currency": "EUR"}},
        headers=api.headers,
    )
    assert response.status_code == 200, response.text
    view = StudyAidView.model_validate(response.json())
    result = view.result
    assert result is not None and result.give_up is not None and result.recovery is not None
    assert result.estimate is not None and _cents(result.estimate) == 150_000
    assert _cents(result.counted_so_far) == 1_840_000
    assert _cents(result.projection) == 2_290_000
    assert result.excess is not None and _cents(result.excess) == 53_600
    assert result.recovery.months == [date(2026, 12, 1)]
    assert _cents(result.recovery.total) == 61_853
    assert [(m.month, m.action.value) for m in result.give_up.months] == [
        (date(2026, 12, 1), "cancel")
    ]
    assert _cents(result.give_up.limit_after) == 2_460_100
    # The view as it stands is unchanged, and the preview wrote nothing.
    live = StudyAidView.model_validate(await api.get("/v1/study-aid"))
    assert live.result is not None and live.result.estimate is not None
    assert _cents(live.result.estimate) == 300_000
    assert await case_rows(services, user_id) == rows
    assert len(await api.events(user_id)) == events


async def _tracking_the_deadline(
    api: Api, services: CommandServices, user_id: UUID, deadline_id: str
) -> None:
    before = len(await api.events(user_id))
    await api.command("track_deadline", {"deadline_id": deadline_id})
    events = await api.events(user_id)
    assert [(e.command, e.actor_kind) for e in events[before:]] == [("track_deadline", USER)]
    assert (await _deadline(services, user_id, deadline_id)).status is DeadlineStatus.TRACKED

    # The card is cleared, and the deadline is under Coming up and on the timeline.
    now = await api.get("/v1/now")
    assert _kinds(now) == []
    assert now["open_deadline_count"] == 1
    coming = [e for e in now["coming_up"] if e["kind"] == "deadline" and e["id"] == deadline_id]
    assert [(e["due"]["value"], e["deadline_kind"]) for e in coming] == [
        (RETURN_BY.isoformat(), "other")
    ]
    timeline = await api.get("/v1/timeline")
    (entry,) = [
        e for e in timeline["entries"] if e["kind"] == "deadline" and e["id"] == deadline_id
    ]
    assert (entry["status"], entry["due"]["value"]) == ("tracked", RETURN_BY.isoformat())
    # Recomputing doesn't raise the year again: the user answered it.
    await _recompute(api)
    assert _kinds(await api.get("/v1/now")) == []


async def _a_non_students_file_is_untouched(
    api: Api, services: CommandServices, user_id: UUID, rows: dict[str, str]
) -> None:
    """Aleksi was seeded before Iida and sees none of it: no card, no finding, no aid facts."""
    assert await case_rows(services, user_id) == rows
    view = StudyAidView.model_validate(await api.get("/v1/study-aid"))
    assert (view.applies, view.reason.value if view.reason else None, view.result) == (
        False,
        "not_a_student",
        None,
    )
    assert _kinds(await api.get("/v1/now")) == []
    facts = (await api.get("/v1/file"))["facts"]
    assert "benefits.study_aid_monthly" not in {f["key"] for f in facts}
    # The preview of someone the card doesn't apply to says so, and writes nothing.
    response = await api.client.post(
        "/v1/study-aid/preview",
        json={"expected_earned": {"cents": 150_000, "currency": "EUR"}},
        headers=api.headers,
    )
    assert response.status_code == 200, response.text
    assert StudyAidView.model_validate(response.json()).applies is False
    assert await case_rows(services, user_id) == rows
