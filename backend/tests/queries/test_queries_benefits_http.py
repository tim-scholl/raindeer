"""GET /v1/benefits with traces over HTTP (task 6.8): Aleksi's seeded file with D12's reviewed
parameters, and rows seeded with a stored assessment. TEST values."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
from query_support import Seeder, register, stored_trace

from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.commands._framework import CommandServices
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import BenefitStatus
from raindeer.evals.seed import load_persona, seed_persona

HA, YT, TT = BenefitCode.HOUSING_ALLOWANCE, BenefitCode.YLEISTUKI, BenefitCode.TOIMEENTULOTUKI


def _citations(node: Any, found: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Every corpus citation in a response: a parameter's source or a step's statute rule."""
    found = [] if found is None else found
    if isinstance(node, dict):
        if node.get("kind") == "corpus":
            found.append(node)
        for value in node.values():
            _citations(value, found)
    elif isinstance(node, list):
        for value in node:
            _citations(value, found)
    return found


async def _aleksi(services: CommandServices, sign_in: Callable[[UUID], None]) -> None:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    persona = load_persona("aleksi")
    sign_in(await seed_persona(services, persona, f"TEST-{new_id()}", benefits=True))


async def test_aleksis_three_benefits_come_with_traces_whose_citations_resolve(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)

    response = await client.get("/v1/benefits")

    assert response.status_code == 200
    items = {item["benefit_code"]: item for item in response.json()["benefits"]}
    assert set(items) == {"housing_allowance", "yleistuki", "toimeentulotuki"}
    for item in items.values():
        assert item["trace"]["steps"], item["benefit_code"]
        assert item["trace"]["reason"] is None
    # Parameters name the section version they were read from: the reviewed seed's.
    parameters = [
        parameter
        for item in items.values()
        for step in item["trace"]["steps"]
        for parameter in step["parameters"]
    ]
    assert parameters
    cited = {
        UUID(p["source"]["section_version_id"])
        for p in parameters
        if p["source"]["kind"] == "corpus"
    }
    assert cited
    for section_version_id in cited:
        assert (
            await client.get(f"/v1/corpus/section-versions/{section_version_id}")
        ).status_code == 200


async def test_a_steps_statute_resolves_to_the_wording_in_force_when_the_corpus_has_it(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    before = _citations((await client.get("/v1/benefits")).json())
    statutes = {(c["statute_id"], c["section_key"]) for c in before if "statute_id" in c}
    assert statutes
    # No statute is in the test corpus yet: the citation is kept, unresolved.
    assert all(c["section_version_id"] is None for c in before if "statute_id" in c)
    async with services.session_factory() as session, session.begin():
        for statute_id, section_key in sorted(statutes):
            await seed_section_version(
                session, statute_id, section_key, valid_from=date(2015, 1, 1)
            )

    after = _citations((await client.get("/v1/benefits")).json())

    cited = [c for c in after if "statute_id" in c]
    assert cited and all(c["section_version_id"] is not None for c in cited)
    for citation in cited:
        detail = await client.get(f"/v1/corpus/section-versions/{citation['section_version_id']}")
        assert detail.status_code == 200
        assert (detail.json()["statute_id"], detail.json()["section_key"]) == (
            citation["statute_id"],
            citation["section_key"],
        )


async def test_overlapping_wordings_leave_that_citation_unresolved_not_the_view_failing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    statutes = {
        (c["statute_id"], c["section_key"])
        for c in _citations((await client.get("/v1/benefits")).json())
        if "statute_id" in c
    }
    overlapped = sorted(statutes)[0]
    async with services.session_factory() as session, session.begin():
        for statute_id, section_key in sorted(statutes):
            await seed_section_version(
                session, statute_id, section_key, valid_from=date(2015, 1, 1)
            )
        # The database does not prevent a second permanent wording in force at once.
        await seed_section_version(
            session, *overlapped, original_version="20250001", valid_from=date(2018, 1, 1)
        )

    response = await client.get("/v1/benefits")

    assert response.status_code == 200
    cited = [c for c in _citations(response.json()) if "statute_id" in c]
    unresolved = {(c["statute_id"], c["section_key"]) for c in cited if not c["section_version_id"]}
    assert unresolved == {overlapped}


async def test_the_latest_decision_comes_with_its_reproduction(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)

    items = {
        item["benefit_code"]: item for item in (await client.get("/v1/benefits")).json()["benefits"]
    }

    housing = items["housing_allowance"]
    reproduction = housing["reproduction"]
    assert reproduction["decision"] == {
        "type": "decision",
        "id": housing["latest_decision"]["id"],
    }
    # The letter's two rows share a date; the later period (September's) is the latest:
    # 412 EUR against the rules' 0 (under the minimum payable).
    assert reproduction["differs"] is True and reproduction["per_day"] is False
    assert reproduction["month"] == "2026-09-01"
    assert reproduction["decision_amount"] == {
        "value": {"cents": 41_200, "currency": "EUR"},
        "provenance": "document",
    }
    assert reproduction["calculated_amount"] == {
        "value": {"cents": 0, "currency": "EUR"},
        "provenance": "calculated",
    }
    assert reproduction["trace"]["steps"]
    # The yleistuki decision states a daily amount and reproduces it.
    daily = items["yleistuki"]["reproduction"]
    assert daily["per_day"] is True and daily["differs"] is False
    assert daily["decision_amount"]["value"] == daily["calculated_amount"]["value"]
    # Toimeentulotuki decisions aren't compared, and Aleksi has none.
    assert items["toimeentulotuki"]["reproduction"] is None


async def test_a_stored_trace_is_served_with_its_inputs_and_sources(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    document = await seed.document()
    decision = await seed.decision(document.id)
    source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    await seed.benefit(
        benefit_code=HA, trace=stored_trace(HA, "TEST-marker", source, month=date(2026, 9, 1))
    )

    (item,) = (await client.get("/v1/benefits")).json()["benefits"]

    (step,) = item["trace"]["steps"]
    assert step["code"] == "housing_allowance.test_step"
    assert step["inputs"][0]["sources"] == [{"type": "decision", "id": str(decision.id)}]
    assert step["inputs"][0]["value"]["provenance"] == "document"
    assert step["rules"][0]["title"] == "TEST-marker"
    assert (item["trace"]["month"], item["missing"]) == ("2026-09-01", [])
    # No compared decision, no reproduction.
    assert item["reproduction"] is None


async def test_a_paid_amount_is_the_decisions_and_a_daily_amount_times_days_is_calculated(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    document = await seed.document()
    decision = await seed.decision(document.id)
    source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    # ADR-0028: the housing allowance is the decision's (document), yleistuki's is daily x 21,5
    # (calculated); the period is the decision's either way.
    await seed.benefit(
        benefit_code=HA,
        trace=stored_trace(HA, "TEST-ha", source, provenance=ProvenanceKind.DOCUMENT),
    )
    await seed.benefit(
        benefit_code=YT,
        status=BenefitStatus.CHANGED,
        trace=stored_trace(
            YT,
            "TEST-yt",
            source,
            status=BenefitStatus.CHANGED,
            provenance=ProvenanceKind.CALCULATED,
        ),
    )
    await seed.benefit(
        benefit_code=TT,
        status=BenefitStatus.MAYBE_ELIGIBLE,
        trace=stored_trace(
            TT,
            "TEST-tt",
            source,
            status=BenefitStatus.MAYBE_ELIGIBLE,
            provenance=ProvenanceKind.ESTIMATED,
        ),
    )

    items = {i["benefit_code"]: i for i in (await client.get("/v1/benefits")).json()["benefits"]}
    summary = {i["benefit_code"]: i for i in (await client.get("/v1/now")).json()["benefits"]}

    shown = {
        c: (i["amount_monthly"]["provenance"], i["period"]["provenance"]) for c, i in items.items()
    }
    assert shown == {
        "housing_allowance": ("document", "document"),
        "yleistuki": ("calculated", "document"),
        "toimeentulotuki": ("estimated", "estimated"),
    }
    assert {c: i["amount_monthly"]["provenance"] for c, i in summary.items()} == {
        "housing_allowance": "document",
        "yleistuki": "calculated",
        "toimeentulotuki": "estimated",
    }


async def test_a_corrected_period_of_the_covering_decision_is_told_by_the_user(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    document = await seed.document()
    decision = await seed.decision(document.id, corrected_fields=[DecisionField.PERIOD])
    source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    await seed.benefit(
        benefit_code=HA,
        trace=stored_trace(HA, "TEST-ha", source, provenance=ProvenanceKind.DOCUMENT),
    )

    (item,) = (await client.get("/v1/benefits")).json()["benefits"]

    assert item["period"]["provenance"] == "user"
    assert item["amount_monthly"]["provenance"] == "document"


async def test_a_trace_that_cant_be_read_leaves_the_benefit_without_one(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    await Seeder(services, user_id).benefit(trace={"steps": [{"code": "TEST"}]})

    response = await client.get("/v1/benefits")

    assert response.status_code == 200
    (item,) = response.json()["benefits"]
    assert (item["trace"], item["missing"], item["reproduction"]) == (None, [], None)
    assert item["amount_monthly"] is not None
