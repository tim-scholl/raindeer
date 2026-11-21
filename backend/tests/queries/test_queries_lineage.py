"""GET /v1/benefits/{id}/lineage: the graph behind a Benefits card's amount. Aleksi's seeded file
(documents read and reviewed by the real commands, benefits recomputed) and rows seeded with a
stored assessment whose facts the real commands made. TEST values."""

import copy
from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
from query_support import Seeder, register, stored_trace
from sqlalchemy import text

from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.seed import load_persona, seed_persona

HA = BenefitCode.HOUSING_ALLOWANCE
RENT = "housing.rent_monthly"
Json = dict[str, Any]


async def _aleksi(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    user_id = await seed_persona(
        services, load_persona("aleksi"), f"TEST-{new_id()}", benefits=True
    )
    sign_in(user_id)
    return user_id


async def _benefits(client: httpx.AsyncClient) -> dict[str, Json]:
    response = await client.get("/v1/benefits")
    assert response.status_code == 200
    return {b["benefit_code"]: b for b in response.json()["benefits"]}


async def _lineage(client: httpx.AsyncClient, benefit_id: str | UUID) -> Json:
    response = await client.get(f"/v1/benefits/{benefit_id}/lineage")
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def _kinds(lineage: Json, kind: str) -> list[Json]:
    return [n for n in lineage["nodes"] if n["kind"] == kind]


def _reaches(lineage: Json, start: str, end: str) -> bool:
    """Whether an edge path leads from node `start` to node `end`."""
    nexts: dict[str, list[str]] = {}
    for edge in lineage["edges"]:
        nexts.setdefault(edge["from_id"], []).append(edge["to_id"])
    seen, queue = set(), [start]
    while queue:
        node = queue.pop()
        if node == end:
            return True
        if node not in seen:
            seen.add(node)
            queue += nexts.get(node, [])
    return False


def _money(node: Any, found: list[Json] | None = None) -> list[Json]:
    """Every money value (`{"cents", "currency"}`) under `node`."""
    found = [] if found is None else found
    if isinstance(node, dict):
        if "cents" in node:
            found.append(node)
        for value in node.values():
            _money(value, found)
    elif isinstance(node, list):
        for value in node:
            _money(value, found)
    return found


def _amounts(lineage: Json) -> list[Json]:
    """The benefit amounts the lineage shows: the amount node, the steps' results and the
    reproduction's two amounts (not the values of facts, which a correction may have replaced)."""
    shown = [n["amount_monthly"] for n in _kinds(lineage, "amount")]
    shown += [n["result"] for n in _kinds(lineage, "step")]
    for node in _kinds(lineage, "reproduction"):
        shown += [node["decision_amount"], node["calculated_amount"]]
    return [a for a in shown if a is not None]


def _served_amounts(card: Json) -> list[Json]:
    served = [card["amount_monthly"]]
    served += [step["result"] for step in card["trace"]["steps"]]
    if card["reproduction"] is not None:
        served += [
            card["reproduction"]["decision_amount"],
            card["reproduction"]["calculated_amount"],
        ]
    return [a for a in served if a is not None]


async def test_a_housing_allowance_from_a_reviewed_document_traces_back_to_it(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    card = (await _benefits(client))["housing_allowance"]

    lineage = await _lineage(client, card["id"])

    assert (lineage["reason"], lineage["trace_reason"]) == (None, None)
    assert lineage["benefit_code"] == "housing_allowance" and lineage["month"] is not None
    documents = [n for n in _kinds(lineage, "source") if n["source"] == "document"]
    assert documents and all(n["object"]["type"] == "document" for n in documents)
    assert all(n["event"] is None for n in documents)
    steps = _kinds(lineage, "step")
    assert [s["position"] for s in steps] == list(range(1, len(steps) + 1))
    # The facts a step reads are the current, confirmed ones, each with its confirming event.
    fed = {e["from_id"] for e in lineage["edges"] if e["relation"] == "input_of"}
    reads = [f for f in _kinds(lineage, "fact") if f["id"] in fed]
    assert reads and all(f["status"] == "confirmed" for f in reads)
    assert all(f["confirmed_by"] is not None for f in reads)
    # document -> fact -> step -> amount: the rent was read from a letter and reviewed.
    rent = next(f for f in reads if f["key"] == RENT)
    assert rent["provenance"] == "document"
    assert (rent["confirmed_by"]["command"], rent["confirmed_by"]["actor_kind"]) == (
        "review_document",
        "user",
    )
    document = next(
        e["from_id"]
        for e in lineage["edges"]
        if e["to_id"] == rent["id"] and e["relation"] == "source_of"
    )
    assert document in {n["id"] for n in documents}
    assert any(e["from_id"] == rent["id"] and e["input_name"] == "rent" for e in lineage["edges"])
    assert _reaches(lineage, document, "amount")
    # The decision the amount is stated by comes from its letter and was confirmed in the review.
    (decision,) = _kinds(lineage, "decision")
    assert decision["confirmed_by"]["command"] == "review_document"
    assert any(
        e["from_id"] == decision["id"] and e["to_id"] == "amount" and e["relation"] == "decided"
        for e in lineage["edges"]
    )
    assert {e["relation"] for e in lineage["edges"] if e["to_id"] == "amount"} <= {
        "result_of",
        "estimate_of",
        "decided",
        "basis_of",
    }


async def test_every_node_has_a_stable_id_and_every_edge_ends_on_a_node(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    cards = await _benefits(client)

    for card in cards.values():
        first = await _lineage(client, card["id"])
        again = await _lineage(client, card["id"])

        ids = [n["id"] for n in first["nodes"]]
        assert len(ids) == len(set(ids))
        assert ids == [n["id"] for n in again["nodes"]]
        assert first["edges"] == again["edges"]
        assert all(e["from_id"] in ids and e["to_id"] in ids for e in first["edges"])


async def test_the_parameters_and_sections_feed_the_steps_with_what_the_card_serves(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    card = (await _benefits(client))["housing_allowance"]
    served = {
        (p["name"], p["valid_from"]) for step in card["trace"]["steps"] for p in step["parameters"]
    }

    lineage = await _lineage(client, card["id"])

    parameters = _kinds(lineage, "parameter")
    assert {(p["name"], p["valid_from"]) for p in parameters} == served
    sections = {s["section_version_id"] for s in _kinds(lineage, "section")}
    cited = {
        p["source"]["section_version_id"] for p in parameters if p["source"]["kind"] == "corpus"
    }
    assert cited and cited <= sections
    for parameter in parameters:
        assert any(
            e["to_id"] == parameter["id"] and e["relation"] == "states" for e in lineage["edges"]
        )
        assert any(
            e["from_id"] == parameter["id"] and e["relation"] == "parameter_of"
            for e in lineage["edges"]
        )


async def test_a_statute_the_step_applies_is_a_section_with_its_wording_when_the_corpus_has_it(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    card = (await _benefits(client))["housing_allowance"]
    before = await _lineage(client, card["id"])
    rules = [e for e in before["edges"] if e["relation"] == "rule_of"]
    assert rules
    unresolved = [n for n in _kinds(before, "section") if n["section_version_id"] is None]
    assert unresolved and all(n["statute_id"] and n["section_key"] for n in unresolved)
    async with services.session_factory() as session, session.begin():
        for node in unresolved:
            await seed_section_version(
                session, node["statute_id"], node["section_key"], valid_from=date(2015, 1, 1)
            )

    after = await _lineage(client, card["id"])

    assert all(n["section_version_id"] is not None for n in _kinds(after, "section"))
    assert all(n["label"] is not None for n in _kinds(after, "section"))


async def test_a_reproduction_that_differs_comes_with_its_open_finding(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    card = (await _benefits(client))["housing_allowance"]
    assert card["reproduction"]["differs"] is True

    lineage = await _lineage(client, card["id"])

    (reproduction,) = _kinds(lineage, "reproduction")
    assert reproduction["differs"] is True
    assert reproduction["decision_amount"] == card["reproduction"]["decision_amount"]
    assert reproduction["calculated_amount"] == card["reproduction"]["calculated_amount"]
    (finding,) = _kinds(lineage, "finding")
    assert (finding["finding_kind"], finding["status"]) == ("calculation_differs", "new")
    assert finding["object"]["type"] == "finding"
    decision = reproduction["decision"]["id"]
    assert any(
        e["from_id"] == f"decision:{decision}"
        and e["to_id"] == reproduction["id"]
        and e["relation"] == "compared"
        for e in lineage["edges"]
    )
    assert any(
        e["from_id"] == reproduction["id"]
        and e["to_id"] == finding["id"]
        and e["relation"] == "raised"
        for e in lineage["edges"]
    )
    # The finding the lineage names is the one Now shows.
    now = (await client.get("/v1/now")).json()
    assert finding["object"]["id"] in str(now)


async def test_a_reproduction_that_agrees_has_no_finding(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)
    card = (await _benefits(client))["yleistuki"]
    assert card["reproduction"]["differs"] is False

    lineage = await _lineage(client, card["id"])

    (reproduction,) = _kinds(lineage, "reproduction")
    assert reproduction["differs"] is False and not _kinds(lineage, "finding")
    assert not any(e["relation"] == "raised" for e in lineage["edges"])


async def test_every_amount_is_the_one_the_benefits_view_serves(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    await _aleksi(services, sign_in)

    for card in (await _benefits(client)).values():
        lineage = await _lineage(client, card["id"])

        shown, served = _amounts(lineage), _served_amounts(card)
        assert shown and all(amount in served for amount in shown), card["benefit_code"]
        (amount,) = _kinds(lineage, "amount")
        assert amount["amount_monthly"] == card["amount_monthly"]
        assert amount["period"] == card["period"]


async def _run(services: CommandServices, user_id: UUID, name: str, input: Json) -> dict[str, UUID]:
    result = await dispatch(
        services,
        name,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    return {ref.status: ref.id for ref in result.objects if ref.type is ObjectType.FACT}


def _rent(cents: int) -> Json:
    return {"type": "money", "value": {"cents": cents}}


async def _benefit_from(services: CommandServices, user_id: UUID, fact_id: UUID) -> str:
    source = ObjectRef(type=ObjectType.FACT, id=fact_id)
    benefit = await Seeder(services, user_id).benefit(
        benefit_code=HA,
        basis=(source,),
        trace=stored_trace(HA, "TEST-onboarding", source, provenance=ProvenanceKind.CALCULATED),
    )
    return str(benefit.id)


async def test_a_fact_from_onboarding_has_the_answer_as_its_source(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    answered = await _run(
        services,
        user_id,
        "answer_onboarding",
        {"answers": [{"key": RENT, "value": _rent(78_000)}]},
    )
    benefit_id = await _benefit_from(services, user_id, answered["confirmed"])

    lineage = await _lineage(client, benefit_id)

    (fact,) = _kinds(lineage, "fact")
    assert (fact["key"], fact["status"]) == (RENT, "confirmed")
    assert fact["value"] == {"type": "money", "value": {"cents": 78_000, "currency": "EUR"}}
    assert fact["confirmed_by"]["command"] == "answer_onboarding"
    assert (fact["confirmed_by"]["actor_kind"], fact["confirmed_by"]["actor_name"]) == (
        "user",
        None,
    )
    (source,) = _kinds(lineage, "source")
    assert source["source"] == "onboarding_answer"
    assert source["object"] == {"type": "fact", "id": str(answered["confirmed"])}
    assert source["event"]["command"] == "answer_onboarding"
    assert _reaches(lineage, source["id"], "amount")
    (step,) = _kinds(lineage, "step")
    assert any(
        e["from_id"] == fact["id"] and e["to_id"] == step["id"] and e["input_name"] == "rent"
        for e in lineage["edges"]
    )


async def test_a_corrected_fact_keeps_the_one_it_replaced(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    first = await _run(
        services,
        user_id,
        "answer_onboarding",
        {"answers": [{"key": RENT, "value": _rent(78_000)}]},
    )
    corrected = await _run(
        services,
        user_id,
        "correct_fact",
        {"fact_id": str(first["confirmed"]), "value": _rent(80_000)},
    )
    benefit_id = await _benefit_from(services, user_id, corrected["confirmed"])

    lineage = await _lineage(client, benefit_id)

    facts = {f["object"]["id"]: f for f in _kinds(lineage, "fact")}
    new, old = facts[str(corrected["confirmed"])], facts[str(first["confirmed"])]
    assert (new["status"], old["status"]) == ("confirmed", "superseded")
    assert new["confirmed_by"]["command"] == "correct_fact"
    assert old["confirmed_by"] is None
    sources = {s["object"]["id"]: s["source"] for s in _kinds(lineage, "source")}
    assert sources == {
        str(corrected["confirmed"]): "correction",
        str(first["confirmed"]): "onboarding_answer",
    }
    assert any(
        e["from_id"] == old["id"] and e["to_id"] == new["id"] and e["relation"] == "replaced_by"
        for e in lineage["edges"]
    )
    # Only the current fact feeds the step.
    (step,) = _kinds(lineage, "step")
    feeders = {e["from_id"] for e in lineage["edges"] if e["to_id"] == step["id"]}
    assert new["id"] in feeders and old["id"] not in feeders
    assert _reaches(lineage, old["id"], "amount")


async def test_a_benefit_without_a_trace_answers_with_its_reason(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    benefit = await Seeder(services, user_id).benefit()

    lineage = await _lineage(client, benefit.id)

    assert (lineage["reason"], lineage["trace_reason"], lineage["month"]) == (
        "no_trace",
        None,
        None,
    )
    (amount,) = lineage["nodes"]
    assert amount["kind"] == "amount" and amount["amount_monthly"]["value"]["cents"] == 83_300
    assert lineage["edges"] == []


async def test_a_trace_that_cant_be_read_answers_like_one_that_isnt_there(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    benefit = await Seeder(services, user_id).benefit(trace={"steps": [{"code": "TEST"}]})

    lineage = await _lineage(client, benefit.id)

    assert lineage["reason"] == "no_trace" and [n["kind"] for n in lineage["nodes"]] == ["amount"]


async def test_steps_sharing_a_code_get_their_own_nodes_and_a_flag_does_not_feed_a_count(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    stored = stored_trace(HA, "TEST-same-code", ObjectRef(type=ObjectType.DECISION, id=new_id()))
    assessment = stored["assessment"]
    assert isinstance(assessment, dict) and isinstance(assessment["trace"], dict)
    first = copy.deepcopy(assessment["trace"]["steps"][0])
    assert isinstance(first, dict)
    earlier = first | {"inputs": [], "result": {"type": "integer", "value": 1}}
    later = first | {
        "inputs": [
            {
                "name": "flag",
                "value": {"type": "boolean", "value": True},
                "provenance": "calculated",
                "sources": [],
            }
        ],
        "result": {"type": "integer", "value": 2},
    }
    assessment["trace"]["steps"] = [earlier, later]
    benefit = await seed.benefit(benefit_code=HA, trace=stored)

    lineage = await _lineage(client, benefit.id)

    steps = _kinds(lineage, "step")
    assert [s["code"] for s in steps] == [earlier["code"]] * 2
    assert len({s["id"] for s in steps}) == 2
    assert not [e for e in lineage["edges"] if e["input_name"] == "flag"]


async def test_a_trace_the_rules_refused_answers_with_the_rules_reason(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    stored = stored_trace(HA, "TEST-refused", ObjectRef(type=ObjectType.DECISION, id=new_id()))
    assessment = stored["assessment"]
    assert isinstance(assessment, dict) and isinstance(assessment["trace"], dict)
    assessment["trace"] |= {"steps": [], "reason": "missing_fact"}
    benefit = await seed.benefit(benefit_code=HA, trace=stored)

    lineage = await _lineage(client, benefit.id)

    assert (lineage["reason"], lineage["trace_reason"]) == ("not_computed", "missing_fact")
    assert not _kinds(lineage, "step")


async def test_another_users_benefit_and_an_unknown_one_are_not_found(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    owner = await register(services)
    benefit = await Seeder(services, owner).benefit()
    sign_in(await register(services))

    for benefit_id in (benefit.id, new_id()):
        response = await client.get(f"/v1/benefits/{benefit_id}/lineage")
        assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_the_lineage_is_read_only(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id = await _aleksi(services, sign_in)
    card = (await _benefits(client))["housing_allowance"]

    async def events() -> int:
        async with services.session_factory() as session:
            rows = await session.execute(
                text("SELECT count(*) FROM events WHERE user_id = :id"), {"id": user_id}
            )
            return int(rows.scalar_one())

    before = await events()
    await _lineage(client, card["id"])

    assert await events() == before
    assert (await _benefits(client))["housing_allowance"] == card


async def test_a_malformed_id_is_a_validation_error(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    sign_in(await register(services))

    assert (await client.get("/v1/benefits/not-a-uuid/lineage")).status_code == 422
