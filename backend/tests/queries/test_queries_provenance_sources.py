"""A deadline's provenance lists the legal sources of its rule and, for Finlex ones, the section
version in force on the day the deadline was computed (task 6.3, ADR-0018). The rule-to-sources
lookup is pure; the endpoint is tested on the database with hand-seeded corpus rows (TEST texts)."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import Seeder, register

from corpus_support import seed_section_version
from raindeer.commands._framework import CommandServices
from raindeer.domain.statuses import DeadlineStatus
from raindeer.engines.deadlines import rules, sources
from raindeer.queries.provenance import rule_sources

APPEAL_RULE = "appeal.kela.housing_allowance.appeal"
KELA_POST = "delivery.kela.post"
COUNTING = (sources.COUNTING_RULE, sources.DEADLINE_HOLIDAYS)


def test_a_rule_id_gives_the_table_sources_and_a_delivery_rule_adds_its_own() -> None:
    window = rules.APPEAL_WINDOWS[0]
    delivery = rules.DELIVERY_RULES[0]
    reply = rules.REPLY_RULES[0]

    assert rule_sources(window.id, None) == window.sources + COUNTING
    assert rule_sources(window.id, delivery.id) == window.sources + delivery.sources + COUNTING
    # The EU reply rule counts by 1182/71, not 150/1930.
    assert rule_sources(reply.id, None) == reply.sources
    # The letter's own period has no row of its own; the delivery rule still has sources.
    assert rule_sources(rules.LETTER_PERIOD_RULE_ID, delivery.id) == delivery.sources + COUNTING


def test_the_counting_rules_are_not_listed_twice() -> None:
    both = (sources.COUNTING_RULE, sources.DEADLINE_HOLIDAYS)
    listed = rule_sources(rules.APPEAL_WINDOWS[0].id, None)
    assert [s for s in listed if s in both] == list(both)
    assert len(set(listed)) == len(listed)


def test_a_rule_id_belongs_to_one_table() -> None:
    ids = [r.id for r in (*rules.DELIVERY_RULES, *rules.APPEAL_WINDOWS, *rules.REPLY_RULES)]
    assert len(ids) == len(set(ids))


def test_an_unknown_rule_has_no_sources() -> None:
    assert rule_sources("test.rule", None) == ()
    assert rule_sources("test.rule", "no.such.rule") == ()


@pytest.fixture
async def user_id(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    user_id = await register(services)
    sign_in(user_id)
    return user_id


async def _provenance_rule(client: httpx.AsyncClient, deadline_id: UUID) -> dict[str, Any]:
    response = await client.get(f"/v1/provenance/deadline/{deadline_id}")
    assert response.status_code == 200, response.text
    (step,) = response.json()["chain"]
    rule: dict[str, Any] = step["rule"]
    return rule


async def test_a_deadline_lists_its_sources_with_the_section_versions_of_its_computation_day(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    # The deadline was computed on 2026-09-29 (the seeder's NOW). Section 34 changed on
    # 2026-12-01: the earlier wording is the one that was in force when the deadline was made.
    async with services.session_factory() as session, session.begin():
        old = await seed_section_version(
            session,
            "938/2014",
            "34",
            original_version="20200000",
            valid_from=date(2015, 1, 1),
            valid_to=date(2026, 12, 1),
        )
        await seed_section_version(
            session, "938/2014", "34", original_version="20260999", valid_from=date(2026, 12, 1)
        )
        period = await seed_section_version(session, "938/2014", "35", valid_from=date(2015, 1, 1))
    deadline = await Seeder(services, user_id).deadline(
        DeadlineStatus.PROPOSED,
        rule_id=APPEAL_RULE,
        rule_inputs={"table_version": rules.TABLE_VERSION, "delivery_rule_id": KELA_POST},
    )

    rule = await _provenance_rule(client, deadline.id)

    listed = {(s["statute_id"], s["section"]): s for s in rule["sources"]}
    assert list(listed) == [
        ("938/2014", "34 §"),
        ("938/2014", "35 §"),
        ("731/2001", "20 a §"),
        ("150/1930", "2 §"),
        ("150/1930", "5 §"),
    ]
    assert listed[("938/2014", "34 §")]["section_version_id"] == str(old.id)
    assert listed[("938/2014", "35 §")]["section_version_id"] == str(period.id)
    # Not in the test corpus: listed all the same, without a version.
    assert listed[("731/2001", "20 a §")]["section_version_id"] is None
    assert listed[("150/1930", "2 §")]["section_version_id"] is None
    assert listed[("938/2014", "34 §")]["url"] == sources.HOUSING_ALLOWANCE_APPEAL.url


async def test_an_eu_source_is_listed_as_text_without_a_section_version(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    deadline = await Seeder(services, user_id).deadline(
        DeadlineStatus.PROPOSED, rule_id=rules.REPLY_RULES[0].id, rule_inputs={}
    )

    rule = await _provenance_rule(client, deadline.id)

    assert [s["statute_id"] for s in rule["sources"]] == [
        "2016/679",
        "1182/71",
        "1182/71",
        "1182/71",
    ]
    assert {s["section_version_id"] for s in rule["sources"]} == {None}


async def test_a_deadline_of_an_unknown_rule_lists_no_sources(
    services: CommandServices, user_id: UUID, client: httpx.AsyncClient
) -> None:
    deadline = await Seeder(services, user_id).deadline()

    assert (await _provenance_rule(client, deadline.id))["sources"] == []
