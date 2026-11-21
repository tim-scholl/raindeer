"""Phase 13 end to end: the lineage of a benefit's amount and the law's versions over HTTP.

The demo's two files, seeded as `just demo` leaves them (the corpus synced from the recorded
Finlex fixtures, the reviewed parameters on it, then the personas): Eero, Aleksi's file after
months of use (`evals/personas/late/aleksi.yaml`), and Jari's (`anna.testi`, `jari.yaml`), both
read on the demo clock, 5.10.2026. No seed data is added or changed (R2): everything the checks
compare is read from the responses, the legal values from the corpus itself (R3).

Eero's housing allowance is paid from the revised decision, while our calculation differs: its
lineage runs from the decision's letter and the confirmed facts, through the law's sections and
parameters and the rule steps, to the amount, the decision's amount and the open
`calculation_differs` finding. Jari's toimeentulotuki cites 1412/1997: its sections list their
versions, § 9's diff against the wording before 26/2026 shows what changed, and § 7 a has a
wording that applies from 1.12.2026.

No model is called. The corpus and the parameters are shared data, so the story runs inside one
transaction that is rolled back, as the phase 6 and 12 flows do.
"""

import base64
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final

import httpx
import pytest
from integration_support import KEY, Api
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk
from raindeer.api.app import create_app
from raindeer.api.deps import get_command_services
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.commands._framework.context import Actor, FrozenClock
from raindeer.config import Settings
from raindeer.corpus.ingest import FixtureSource, sync_statute
from raindeer.corpus.snapshots import InMemoryCorpusSnapshotStore
from raindeer.domain.corpus import Language
from raindeer.evals.seed import load_late_stage, load_persona, seed_late_stage, seed_persona
from raindeer.evals.what_if.chat_cases import seed_reviewed_parameters
from raindeer.storage.memory import InMemoryDocumentStore

EERO_SUB: Final = "TEST-phase13-eero"
JARI_SUB: Final = "TEST-phase13-jari"
# The demo's fixed instant, 2026-10-05T09:00+03:00 (ADR-0027).
DEMO_NOW: Final = datetime(2026, 10, 5, 6, tzinfo=UTC)
# The statutes the reviewed parameters cite (`corpus/parameters.yaml`).
STATUTES: Final = ("938/2014", "1412/1997", "48/2026")
Json = dict[str, Any]


@dataclass(frozen=True)
class Story:
    eero: Api
    jari: Api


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


@pytest.fixture
async def story(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    stub: JwksStub,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Story]:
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
    snapshots = InMemoryCorpusSnapshotStore()
    for statute_id in STATUTES:
        await sync_statute(
            statute_id,
            languages=(Language.FIN,),
            source=FixtureSource(),
            snapshots=snapshots,
            session_factory=factory,
            actor=Actor.system("corpus-sync"),
            clock=None,
        )
    await seed_reviewed_parameters(factory)
    services = CommandServices(
        session_factory=factory,
        key_provider=app.state.key_provider,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FrozenClock(DEMO_NOW),
        registry=registry,
    )
    app.dependency_overrides[get_command_services] = lambda: services
    await seed_late_stage(services, load_late_stage("aleksi"), EERO_SUB)
    await seed_persona(services, load_persona("jari"), JARI_SUB, benefits=True)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield Story(
            eero=Api(client=client, services=services, sub=EERO_SUB),
            jari=Api(client=client, services=services, sub=JARI_SUB),
        )


# --- Eero: the housing allowance's lineage ------------------------------------------------------


async def test_eeros_housing_allowance_lineage_runs_from_the_letter_to_the_finding(
    story: Story,
) -> None:
    api = story.eero
    card = await _card(api, "housing_allowance")
    assert card["status"] == "paid"

    lineage = await api.get(f"/v1/benefits/{card['id']}/lineage")

    assert (lineage["reason"], lineage["trace_reason"]) == (None, None)
    assert lineage["benefit_code"] == "housing_allowance"
    ids = [n["id"] for n in lineage["nodes"]]
    assert len(ids) == len(set(ids))
    assert all(e["from_id"] in ids and e["to_id"] in ids for e in lineage["edges"])
    await _the_decisions_document(lineage)
    _confirmed_facts_with_their_event(lineage)
    await _the_laws_sections_and_parameters(api, lineage)
    _the_rule_steps_lead_to_the_amount(lineage)
    await _the_amount_and_the_decisions(api, card, lineage)


async def _card(api: Api, benefit_code: str) -> Json:
    (card,) = [
        b for b in (await api.get("/v1/benefits"))["benefits"] if b["benefit_code"] == benefit_code
    ]
    assert isinstance(card, dict)
    return card


async def _the_decisions_document(lineage: Json) -> None:
    (decision,) = _of(lineage, "decision")
    assert decision["confirmed_by"]["command"] == "review_document"
    assert decision["confirmed_by"]["actor_kind"] == "user"
    document = f"document:{decision['decision']['document_id']}"
    (source,) = [n for n in _of(lineage, "source") if n["id"] == document]
    assert (source["source"], source["document_type"]) == ("document", "kela_decision")
    assert source["object"] == {"type": "document", "id": decision["decision"]["document_id"]}
    assert _edge(lineage, document, decision["id"], "source_of")


def _confirmed_facts_with_their_event(lineage: Json) -> None:
    fed = {e["from_id"] for e in lineage["edges"] if e["relation"] == "input_of"}
    reads = [f for f in _of(lineage, "fact") if f["id"] in fed]
    assert reads
    for fact in reads:
        assert fact["status"] == "confirmed"
        event = fact["confirmed_by"]
        assert event is not None
        assert (event["command"], event["actor_kind"]) in {
            ("answer_onboarding", "user"),
            ("review_document", "user"),
        }
        assert event["event_id"] and event["created_at"]
        # Every fact has a source node, and it leads on through the fact to the amount.
        (source_edge,) = [
            e for e in lineage["edges"] if e["to_id"] == fact["id"] and e["relation"] == "source_of"
        ]
        assert _reaches(lineage, source_edge["from_id"], "amount")
    # At least one is read from a document: the decision's letter or the rental agreement.
    assert any(f["provenance"] == "document" for f in reads)


async def _the_laws_sections_and_parameters(api: Api, lineage: Json) -> None:
    sections = [s for s in _of(lineage, "section") if s["statute_id"] == "938/2014"]
    assert sections and all(s["section_version_id"] for s in sections)
    for section in sections:
        served = await api.get(f"/v1/corpus/section-versions/{section['section_version_id']}")
        assert (served["statute_id"], served["section_key"]) == (
            "938/2014",
            section["section_key"],
        )
        assert served["subsections"]
        versions = await api.get(
            f"/v1/corpus/section-versions/{section['section_version_id']}/versions"
        )
        assert section["section_version_id"] in [v["id"] for v in versions["versions"]]
    section_ids = {s["id"] for s in sections}
    parameters = _of(lineage, "parameter")
    cited = [p for p in parameters if p["source"]["kind"] == "corpus"]
    assert cited
    for parameter in cited:
        # A parameter the act states: stated by its section, and it feeds a step.
        assert f"section:{parameter['source']['section_version_id']}" in section_ids
        assert _edge(
            lineage,
            f"section:{parameter['source']['section_version_id']}",
            parameter["id"],
            "states",
        )
    for parameter in parameters:
        assert any(
            e["from_id"] == parameter["id"] and e["relation"] == "parameter_of"
            for e in lineage["edges"]
        )
    # Each section applies in a step (`rule_of`).
    ruled = {e["from_id"] for e in lineage["edges"] if e["relation"] == "rule_of"}
    assert section_ids <= ruled


def _the_rule_steps_lead_to_the_amount(lineage: Json) -> None:
    steps = _of(lineage, "step")
    assert [s["position"] for s in steps] == list(range(1, len(steps) + 1))
    assert all(s["code"].startswith("housing_allowance.") for s in steps)
    assert all(s["id"] == f"step:{s['position']}:{s['code']}" for s in steps)
    # The paid amount is the decision's: the last step is an estimate of it, not its source.
    assert _edge(lineage, steps[-1]["id"], "amount", "estimate_of")
    assert _reaches(lineage, steps[0]["id"], "amount")


async def _the_amount_and_the_decisions(api: Api, card: Json, lineage: Json) -> None:
    (amount,) = _of(lineage, "amount")
    assert amount["amount_monthly"] == card["amount_monthly"]
    assert amount["period"] == card["period"]
    assert amount["object"] == {"type": "benefit", "id": card["id"]}
    (decision,) = _of(lineage, "decision")
    assert _edge(lineage, decision["id"], "amount", "decided")

    # The decision's amount against ours, as the card serves them.
    (reproduction,) = _of(lineage, "reproduction")
    assert reproduction["differs"] is True
    assert reproduction["decision_amount"] == card["reproduction"]["decision_amount"]
    assert reproduction["calculated_amount"] == card["reproduction"]["calculated_amount"]
    assert reproduction["decision_amount"] == card["amount_monthly"]
    assert reproduction["calculated_amount"] != reproduction["decision_amount"]
    assert reproduction["decision"] == decision["object"]
    assert _edge(lineage, decision["id"], reproduction["id"], "compared")

    # The open finding the difference raised is the one Now shows.
    (finding,) = _of(lineage, "finding")
    assert (finding["finding_kind"], finding["status"]) == ("calculation_differs", "new")
    assert _edge(lineage, reproduction["id"], finding["id"], "raised")
    now = await api.get("/v1/now")
    (card_on_now,) = [f for f in now["findings"] if f["id"] == finding["object"]["id"]]
    assert card_on_now["kind"] == "calculation_differs"
    assert _reaches(lineage, f"document:{decision['decision']['document_id']}", finding["id"])


# --- Jari: the law's versions and their diff ----------------------------------------------------


async def test_a_cited_section_of_1412_1997_lists_its_versions_and_shows_what_changed(
    story: Story,
) -> None:
    api = story.jari
    card = await _card(api, "toimeentulotuki")
    assert card["status"] == "paid"
    lineage = await api.get(f"/v1/benefits/{card['id']}/lineage")
    sections = {
        s["section_key"]: s for s in _of(lineage, "section") if s["statute_id"] == "1412/1997"
    }
    # The trace cites § 9 (the basic amount) and § 7 a.
    assert {"9", "7a"} <= set(sections)

    await _section_9_and_its_diff(api, lineage, sections["9"])
    await _section_7a_has_a_newer_wording(api, sections["7a"])


async def _section_9_and_its_diff(api: Api, lineage: Json, node: Json) -> None:
    cited_id = node["section_version_id"]
    # The card cites the wording of § 9 that a rule step applies.
    assert any(e["from_id"] == node["id"] and e["relation"] == "rule_of" for e in lineage["edges"])
    cited = await api.get(f"/v1/corpus/section-versions/{cited_id}")
    versions = await api.get(f"/v1/corpus/section-versions/{cited_id}/versions")
    assert (versions["statute_id"], versions["section_key"], versions["language"]) == (
        "1412/1997",
        "9",
        "fin",
    )
    wordings = versions["versions"]
    assert len(wordings) > 1
    # Oldest first, and the cited wording among them.
    order = [(v["valid_from"], v["id"]) for v in wordings]
    assert order == sorted(order)
    assert cited_id in [v["id"] for v in wordings]

    # The wording in force until the cited one began is the previous version.
    (previous,) = [
        v
        for v in wordings
        if v["valid_to"] == cited["valid_from"] and not v["temporary"] and not v["superseded_at"]
    ]
    diff = await api.get(f"/v1/corpus/section-versions/{cited_id}/diff?against={previous['id']}")
    assert diff["changed"] is True
    assert (diff["older"]["id"], diff["newer"]["id"]) == (previous["id"], cited_id)
    changed = [s for s in diff["subsections"] if s["change"] == "changed"]
    assert changed
    kinds = {run["kind"] for s in changed for run in s["runs"]}
    assert {"equal", "insert", "delete"} <= kinds
    assert any(run["text"].strip() for s in changed for run in s["runs"] if run["kind"] != "equal")
    # The same pair the other way round is the same comparison, older to newer.
    again = await api.get(f"/v1/corpus/section-versions/{previous['id']}/diff?against={cited_id}")
    assert again == diff


async def _section_7a_has_a_newer_wording(api: Api, node: Json) -> None:
    cited_id = node["section_version_id"]
    cited = await api.get(f"/v1/corpus/section-versions/{cited_id}")
    today = date.fromisoformat((await api.get("/v1/me"))["today"])
    assert today == DEMO_NOW.date()
    # The wording cited for the demo day still applies today and ends where the next begins.
    assert date.fromisoformat(cited["valid_from"]) <= today
    assert cited["valid_to"] == "2026-12-01"

    versions = (await api.get(f"/v1/corpus/section-versions/{cited_id}/versions"))["versions"]
    (newer,) = [
        v
        for v in versions
        if v["valid_from"] == "2026-12-01" and not v["superseded_at"] and not v["repealed"]
    ]
    assert newer["valid_to"] is None
    wording = await api.get(f"/v1/corpus/section-versions/{newer['id']}")
    assert wording["valid_from"] == "2026-12-01"
    assert wording["subsections"] and wording["subsections"] != cited["subsections"]
    diff = await api.get(f"/v1/corpus/section-versions/{newer['id']}/diff?against={cited_id}")
    assert diff["changed"] is True
    assert (diff["older"]["id"], diff["newer"]["id"]) == (cited_id, newer["id"])


# --- Helpers ----------------------------------------------------------------------------------


def _of(lineage: Json, kind: str) -> list[Json]:
    return [n for n in lineage["nodes"] if n["kind"] == kind]


def _edge(lineage: Json, from_id: str, to_id: str, relation: str) -> bool:
    return any(
        e["from_id"] == from_id and e["to_id"] == to_id and e["relation"] == relation
        for e in lineage["edges"]
    )


def _reaches(lineage: Json, start: str, end: str) -> bool:
    """Whether an edge path leads from node `start` to node `end`."""
    nexts: dict[str, list[str]] = {}
    for edge in lineage["edges"]:
        nexts.setdefault(edge["from_id"], []).append(edge["to_id"])
    seen: set[str] = set()
    queue = [start]
    while queue:
        node = queue.pop()
        if node == end:
            return True
        if node not in seen:
            seen.add(node)
            queue += nexts.get(node, [])
    return False
