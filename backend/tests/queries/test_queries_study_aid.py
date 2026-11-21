"""GET /v1/study-aid and POST /v1/study-aid/preview (ADR-0034, 4; phase 12): the study grant's
income limit computed on read from the confirmed facts, no write and no event. TEST values:
aid of 100,00 EUR in every month of 2026 (limit 13 416, tolerance 374), earned income 1 500,00
in January to August, the clock on 2026-09-29."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import Seeder, register

from corpus_support import seed_rule_parameters
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import EventRepository
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import CodeValue, Money, MoneyValue
from raindeer.intake.facts import month_bounds

AID = "benefits.study_aid_monthly"
EARNED = "income.earned_monthly_gross"
STUDENT = CodeValue(value="student")


def _cents(euros: float) -> int:
    return round(euros * 100)


@pytest.fixture(autouse=True)
async def _parameters(services: CommandServices) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)


async def _months(
    seeder: Seeder, key: str, months: range, euros: int, year: int = 2026, **values: Any
) -> None:
    for month in months:
        first, last = month_bounds(date(year, month, 1))
        await seeder.fact(
            key=key,
            value=MoneyValue(value=Money(cents=_cents(euros))),
            valid_from=first,
            valid_to=last,
            **values,
        )


async def _student(services: CommandServices, sign_in: Callable[[UUID], None]) -> Seeder:
    """A student with 12 months of aid and earned income in January to August."""
    user_id = await register(services)
    sign_in(user_id)
    seeder = Seeder(services, user_id)
    await seeder.fact(key="situation.main", value=STUDENT)
    await _months(seeder, AID, range(1, 13), 100)
    await _months(seeder, EARNED, range(1, 9), 1500)
    return seeder


def _money(view: dict[str, Any]) -> tuple[int, str]:
    return view["value"]["cents"], view["provenance"]


async def test_a_students_year_with_the_figures_their_provenance_and_the_months(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    response = await client.get("/v1/study-aid")

    assert response.status_code == 200
    body = response.json()
    assert (body["today"], body["year"], body["applies"], body["reason"]) == (
        "2026-09-29",
        2026,
        True,
        None,
    )
    result = body["result"]
    assert result["month"] == "2026-09-01"
    assert result["aid_months"] == 12
    assert _money(result["limit"]) == (1_341_600, "calculated")
    assert _money(result["tolerance"]) == (37_400, "calculated")
    assert _money(result["counted_so_far"]) == (1_200_000, "calculated")
    assert _money(result["estimate"]) == (150_000, "estimated")
    assert _money(result["projection"]) == (1_800_000, "estimated")
    assert _money(result["headroom"]) == (179_000, "calculated")
    assert _money(result["excess"]) == (458_400, "estimated")
    # 3 months recovered, December first: 300,00 + 7,5 % = 22,50.
    recovery = result["recovery"]
    assert recovery["months"] == ["2026-12-01", "2026-11-01", "2026-10-01"]
    assert (_money(recovery["aid"])[0], _money(recovery["surcharge"])[0]) == (30_000, 2_250)
    assert _money(recovery["total"]) == (32_250, "estimated")
    # 2 months to give up, the planned December and November; 10 aid months: 17 890.
    give_up = result["give_up"]
    assert [(m["month"], m["action"], m["aid"]["cents"]) for m in give_up["months"]] == [
        ("2026-12-01", "cancel", 10_000),
        ("2026-11-01", "cancel", 10_000),
    ]
    assert _money(give_up["limit_after"]) == (1_789_000, "estimated")
    assert result["provenance"] == "estimated"
    assert "earned_income_estimated" in result["trace"]["assumptions"]


async def test_the_months_say_where_each_value_comes_from(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    months = (await client.get("/v1/study-aid")).json()["result"]["months"]

    assert [m["month"] for m in months] == [f"2026-{n:02d}-01" for n in range(1, 13)]
    january, september, october = months[0], months[8], months[9]
    assert (january["earned_basis"], january["aid_status"]) == ("confirmed", "paid")
    assert _money(january["earned"]) == (150_000, "user")
    assert january["earned_fact"] is not None and january["aid_fact"] is not None
    assert (september["earned_basis"], september["aid_status"]) == ("estimated", "paid")
    assert _money(september["earned"]) == (150_000, "estimated")
    assert _money(september["counted"]) == (150_000, "estimated")
    assert october["aid_status"] == "planned"
    assert (october["given_up"], october["other_fact"]) == (False, None)


async def test_the_trace_cites_kelas_pages_and_marks_estimate_steps(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    trace = (await client.get("/v1/study-aid")).json()["result"]["trace"]

    steps = {step["code"]: step for step in trace["steps"]}
    assert steps["study_aid.limit"]["result"]["provenance"] == "calculated"
    assert steps["study_aid.counted_so_far"]["result"]["provenance"] == "calculated"
    assert steps["study_aid.projection"]["result"]["provenance"] == "estimated"
    assert steps["study_aid.recovery_total"]["result"]["provenance"] == "estimated"
    for step in trace["steps"]:
        assert step["rules"], step["code"]
        assert {rule["kind"] for rule in step["rules"]} == {"external"}
    limit = steps["study_aid.limit"]
    assert {p["name"] for p in limit["parameters"]} == {
        "study_aid.aid_month_limit",
        "study_aid.other_month_limit",
    }
    assert limit["rules"][0]["url"] == "https://www.kela.fi/tulojen-vaikutus-korkeakoulussa"


async def test_a_non_student_is_told_the_card_doesnt_apply(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seeder = Seeder(services, user_id)
    await seeder.fact(key="situation.main", value=CodeValue(value="full_time_work"))
    await _months(seeder, AID, range(1, 13), 100)

    body = (await client.get("/v1/study-aid")).json()

    assert body == {
        "today": "2026-09-29",
        "year": 2026,
        "applies": False,
        "reason": "not_a_student",
        "return_by": "2027-04-30",
        "result": None,
    }


async def test_a_user_without_a_situation_isnt_a_student(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    body = (await client.get("/v1/study-aid")).json()

    assert (body["applies"], body["reason"], body["result"]) == (False, "not_a_student", None)


async def test_a_student_without_aid_months_gets_the_reason_and_the_months(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seeder = Seeder(services, user_id)
    await seeder.fact(key="situation.main", value=STUDENT)
    await _months(seeder, EARNED, range(1, 9), 1500)

    body = (await client.get("/v1/study-aid")).json()

    assert (body["applies"], body["reason"]) == (True, "no_aid_months")
    result = body["result"]
    assert (result["aid_months"], result["limit"], result["recovery"]) == (0, None, None)
    assert result["trace"]["reason"] == "no_aid_months" and result["trace"]["steps"] == []
    assert len(result["months"]) == 12


async def test_without_reviewed_parameters_for_the_year_the_view_says_so(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seeder = await _student(services, sign_in)
    await _months(seeder, AID, range(1, 5), 100, year=2024)

    # Kela's first published period is 2025: nothing is served for 2024.
    body = (await client.get("/v1/study-aid", params={"year": 2024})).json()

    assert (body["year"], body["applies"], body["reason"]) == (2024, True, "missing_parameter")
    assert body["result"]["limit"] is None


async def test_another_year_can_be_asked_for(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seeder = await _student(services, sign_in)
    await _months(seeder, AID, range(9, 13), 100, year=2025)

    body = (await client.get("/v1/study-aid", params={"year": 2025})).json()

    assert body["result"]["aid_months"] == 4
    assert _money(body["result"]["limit"])[0] == 4 * 111_800 + 8 * 335_500


async def test_the_view_carries_the_return_date_the_deadline_table_gives_for_its_year(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    this_year = (await client.get("/v1/study-aid")).json()
    last_year = (await client.get("/v1/study-aid", params={"year": 2025})).json()
    previewed = (
        await client.post("/v1/study-aid/preview", json={"year": 2025, "given_up": []})
    ).json()

    # `study_aid.voluntary_return`: 30 April of the year after the one asked for.
    assert this_year["return_by"] == "2027-04-30"
    assert last_year["return_by"] == "2026-04-30"
    assert previewed["return_by"] == "2026-04-30"


@pytest.mark.parametrize("year", ["1900", "2100", "x"])
async def test_a_year_outside_the_calendar_is_refused(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    year: str,
) -> None:
    await _student(services, sign_in)
    assert (await client.get("/v1/study-aid", params={"year": year})).status_code == 422


async def test_a_view_writes_nothing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seeder = await _student(services, sign_in)
    async with services.session_factory() as session:
        before = await EventRepository(session, seeder.user_id).list()

    await client.get("/v1/study-aid")
    await client.post("/v1/study-aid/preview", json={"expected_earned": {"cents": 50_000}})

    async with services.session_factory() as session:
        assert await EventRepository(session, seeder.user_id).list() == before


async def test_a_preview_with_lower_pay_for_the_estimated_months(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    response = await client.post(
        "/v1/study-aid/preview", json={"expected_earned": {"cents": 50_000}}
    )

    assert response.status_code == 200
    result = response.json()["result"]
    # September (the clock's month) to December at 500: 12 000 + 4 x 500 = 14 000, excess 584.
    assert _money(result["estimate"]) == (50_000, "estimated")
    assert _money(result["projection"]) == (1_400_000, "estimated")
    assert _money(result["excess"])[0] == 58_400
    assert result["recovery"]["months"] == ["2026-12-01"]
    # 100,00 + 7,5 % = 107,50.
    assert _money(result["recovery"]["total"])[0] == 10_750
    assert [m["month"] for m in result["give_up"]["months"]] == ["2026-12-01"]
    # 11 aid months: 11 x 1 118 + 3 355 = 15 653.
    assert _money(result["give_up"]["limit_after"])[0] == 1_565_300
    september = result["months"][8]
    assert (september["earned_basis"], _money(september["earned"])) == (
        "expected",
        (50_000, "estimated"),
    )


async def test_a_preview_with_months_given_up(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    response = await client.post(
        "/v1/study-aid/preview", json={"given_up": ["2026-12-01", "2026-11-01"]}
    )

    result = response.json()["result"]
    # 10 aid months: limit 17 890, excess 110 is within the tolerance.
    assert (result["aid_months"], _money(result["limit"])[0]) == (10, 1_789_000)
    assert _money(result["excess"])[0] == 11_000
    assert result["recovery"]["months"] == [] and result["give_up"]["months"] == []
    assert [m["given_up"] for m in result["months"]][9:] == [False, True, True]


async def test_a_preview_without_a_body_is_the_view(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)

    shown = (await client.get("/v1/study-aid")).json()
    previewed = (await client.post("/v1/study-aid/preview", json={})).json()

    assert previewed == shown


@pytest.mark.parametrize(
    ("body", "loc", "type"),
    [
        # Giving up a month that has no aid, or isn't of the year.
        ({"given_up": ["2025-12-01"]}, ["body", "given_up"], "not_an_aid_month"),
        # Every month from the clock's has its own earned income here: nothing is estimated.
        (
            {"expected_earned": {"cents": 100_000}},
            ["body", "expected_earned"],
            "no_estimated_month",
        ),
    ],
)
async def test_a_preview_the_engine_refuses_is_a_422_naming_the_input(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    body: dict[str, Any],
    loc: list[str],
    type: str,
) -> None:
    seeder = await _student(services, sign_in)
    if type == "no_estimated_month":
        await _months(seeder, EARNED, range(9, 13), 1500)

    response = await client.post("/v1/study-aid/preview", json=body)

    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": loc, "type": type}]


@pytest.mark.parametrize(
    "body",
    [
        {"expected_earned": {"cents": -1}},
        {"expected_earned": 500},
        {"given_up": ["2026-12-15"]},
        {"given_up": ["2026-12-01", "2026-12-01"]},
        {"year": 1900},
        {"note": "x"},
    ],
)
async def test_a_malformed_preview_is_a_422(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    body: dict[str, Any],
) -> None:
    await _student(services, sign_in)
    assert (await client.post("/v1/study-aid/preview", json=body)).status_code == 422


async def test_a_preview_for_a_non_student_says_the_card_doesnt_apply(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    body = (await client.post("/v1/study-aid/preview", json={"given_up": ["2026-12-01"]})).json()

    assert (body["applies"], body["reason"], body["result"]) == (False, "not_a_student", None)


async def test_proposed_facts_dont_count(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seeder = await _student(services, sign_in)
    await _months(seeder, AID, range(1, 2), 999, status=FactStatus.PROPOSED)

    result = (await client.get("/v1/study-aid")).json()["result"]

    assert result["months"][0]["aid"]["value"]["cents"] == 10_000


async def test_another_users_aid_isnt_read(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _student(services, sign_in)
    other = await register(services)
    sign_in(other)
    await Seeder(services, other).fact(key="situation.main", value=STUDENT)

    body = (await client.get("/v1/study-aid")).json()

    assert body["reason"] == "no_aid_months"
