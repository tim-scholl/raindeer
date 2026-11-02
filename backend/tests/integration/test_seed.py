"""The seed command on the test database (task 7.2): a persona's case file built through
commands from the golden documents, with no model call.

Aleksi's seeded case file must show what `test_phase3_flow.py` reaches from the same documents
through upload, intake and review: his two Kela benefits, the revised decision's deadline card
and September's income mismatch.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, time
from typing import Any, Final, NoReturn
from uuid import UUID

import httpx2
import pytest
from integration_support import Api, settable_clock, user_id_of

from raindeer.db.repositories import DeadlineRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.statuses import DeadlineStatus
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import PERSONAS, Persona, load_persona, seed_persona
from raindeer.queries._view import open_view

USER, SYSTEM = ActorKind.USER, ActorKind.SYSTEM
GOLDEN = load_golden(GOLDEN_DIR)
SEPTEMBER: Final = "2026-09-01"


@pytest.fixture(autouse=True)
def no_model_requests(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every model request goes through an `httpx2` client: the seed must send none."""
    sent: list[str] = []

    async def refuse(self: httpx2.AsyncClient, request: httpx2.Request, **_: Any) -> NoReturn:
        sent.append(str(request.url))
        raise AssertionError("the seed sent a model request")

    monkeypatch.setattr(httpx2.AsyncClient, "send", refuse)
    yield sent
    assert sent == []


async def _seed(api: Api, persona: Persona) -> UUID:
    """Seed for the API's subject; afterwards the views read on the persona's seeding day."""
    user_id = await seed_persona(api.services, persona, api.sub)
    api.user_ids.append(user_id)
    settable_clock(api).value = datetime.combine(persona.seeded_on, time(9), UTC)
    return user_id


def _expected_events(persona: Persona) -> list[tuple[str, ActorKind, str]]:
    """The commands the seed runs, without the cross-checks and deadline tracking."""
    events = [("register_user", SYSTEM, "seed"), ("answer_onboarding", USER, "me")]
    for document_id in persona.documents:
        failure = GOLDEN[document_id].expected_failure
        outcome = "record_extraction" if failure is None else "fail_document"
        events += [
            ("register_document", USER, "me"),
            ("start_document_intake", SYSTEM, "intake"),
            (outcome, SYSTEM, "intake"),
        ]
    return events


async def _events(api: Api, user_id: UUID) -> list[tuple[str, ActorKind, str]]:
    me = str(user_id)
    return [
        (e.command, e.actor_kind, "me" if e.actor_id == me else e.actor_id)
        for e in await api.events(user_id)
    ]


async def test_seeding_aleksi_gives_the_phase3_now_view(api: Api) -> None:
    persona = load_persona("aleksi")
    user_id = await _seed(api, persona)

    events = await _events(api, user_id)
    loaded = len(_expected_events(persona))
    assert events[:loaded] == _expected_events(persona)
    extracted = [d for d in persona.documents if GOLDEN[d].expected_failure is None]
    assert len(extracted) == 7
    reviews = [e for e in events[loaded:] if e[0] != "record_crosscheck"]
    # His one found deadline stays untracked: nothing after the reviews but cross-checks.
    assert reviews == [("review_document", USER, "me")] * len(extracted)
    assert {e for e in events[loaded:] if e[0] == "record_crosscheck"} <= {
        ("record_crosscheck", SYSTEM, "crosscheck")
    }

    now = await api.get("/v1/now")
    assert sorted(f["kind"] for f in now["findings"]) == ["deadline_found", "income_mismatch"]
    # No rules engine before phase 6, so no benefits, as in test_phase3_flow.
    assert now["benefits"] == []
    (mismatch,) = [f for f in now["findings"] if f["kind"] == "income_mismatch"]
    (deadline_card,) = [f for f in now["findings"] if f["kind"] == "deadline_found"]

    # His two Kela letters, every period row active: yleistuki, and the revised housing
    # allowance with its August and September rows.
    documents = (await api.get("/v1/documents"))["documents"]
    assert len(documents) == len(persona.documents)
    letters = {}
    for document in [d for d in documents if d["type"] == "kela_decision"]:
        detail = await api.get(f"/v1/documents/{document['id']}")
        assert {d["status"] for d in detail["decisions"]} == {"active"}
        (benefit,) = {d["benefit"] for d in detail["decisions"]}
        letters[benefit] = [d["id"] for d in detail["decisions"]]
    assert sorted(letters) == ["housing_allowance", "yleistuki"]
    assert (len(letters["yleistuki"]), len(letters["housing_allowance"])) == (1, 2)
    decision_ids = letters["housing_allowance"]
    september = await _september_row(api, decision_ids)
    facts = (await api.get("/v1/file"))["facts"]
    sources = [
        _confirmed_fact_id(facts, "income.earned_monthly_gross"),
        _confirmed_fact_id(facts, "income.other_monthly"),
    ]
    # The same values as test_phase3_flow: 812,50 € wages + 597,60 € yleistuki against 1 650,00 €.
    assert mismatch["payload"] == {
        "kind": "income_mismatch",
        "period": {"start": SEPTEMBER, "end": "2026-09-30"},
        "expected": {"cents": 165_000, "currency": "EUR"},
        "expected_source": {"type": "decision", "id": september},
        "observed": {"cents": 141_010, "currency": "EUR"},
        "observed_sources": [{"type": "fact", "id": source} for source in sources],
    }
    assert mismatch["severity"] == "attention"
    deadline = deadline_card["payload"]
    assert (deadline["due_date"], deadline["assumptions"]) == ("2026-10-23", ["letter_period_only"])
    assert deadline["source_decision"]["id"] in decision_ids


async def test_seeding_twice_gives_the_same_case_file(api: Api) -> None:
    persona = load_persona("aleksi")
    first = await _seed(api, persona)
    before = await _case_file(api)
    events = await _events(api, first)
    second = await _seed(api, persona)
    assert second != first
    assert await _case_file(api) == before
    # The same commands by the same actors, the seed's registration included.
    assert await _events(api, second) == events
    # The first case file is gone: its user is a tombstone without events.
    assert [e[0] for e in await _events(api, first)] == ["delete_account"]


@pytest.mark.parametrize("name", PERSONAS)
async def test_every_persona_seeds(api: Api, name: str) -> None:
    persona = load_persona(name)
    await api.get("/v1/now")
    # The subject's first sign-in registered a user; the seed replaces that case file.
    signed_in = await user_id_of(api)
    user_id = await _seed(api, persona)
    assert user_id != signed_in

    documents = (await api.get("/v1/documents"))["documents"]
    expected = sorted(
        "failed" if GOLDEN[d].expected_failure else "reviewed" for d in persona.documents
    )
    assert sorted(d["status"] for d in documents) == expected
    now = await api.get("/v1/now")
    assert "document_review" not in {f["kind"] for f in now["findings"]}
    facts = (await api.get("/v1/file"))["facts"]
    assert "proposed" not in {f["status"] for f in facts}
    statuses = await _deadline_statuses(api, user_id)
    assert statuses.count(DeadlineStatus.PROPOSED) == len(persona.untracked_deadlines)
    assert set(statuses) <= {DeadlineStatus.PROPOSED, DeadlineStatus.TRACKED}
    events = await _events(api, user_id)
    assert {e[1:] for e in events} <= {
        (SYSTEM, "seed"),
        (SYSTEM, "intake"),
        (SYSTEM, "crosscheck"),
        (USER, "me"),
    }


# --- Helpers ----------------------------------------------------------------------------------


async def _september_row(api: Api, decision_ids: list[str]) -> str:
    for decision_id in decision_ids:
        decision = await api.get(f"/v1/decisions/{decision_id}")
        if decision["period"] and decision["period"]["value"]["start"] == SEPTEMBER:
            return decision_id
    raise AssertionError("no September row in the revised decision")


def _confirmed_fact_id(facts: list[dict[str, Any]], key: str) -> str:
    (fact,) = [
        f
        for f in facts
        if f["key"] == key and f["status"] == "confirmed" and f["valid_from"] == SEPTEMBER
    ]
    return str(fact["id"])


async def _deadline_statuses(api: Api, user_id: UUID) -> list[DeadlineStatus]:
    async with open_view(api.services, user_id) as view:
        return [d.status for d in await view.repo(DeadlineRepository).list()]


async def _case_file(api: Api) -> Any:
    """What the views show, with every id replaced by its order of first appearance."""
    paths = ("/v1/now", "/v1/file", "/v1/documents", "/v1/benefits", "/v1/timeline")
    views = [await api.get(path) for path in paths]
    ids: dict[str, str] = {}
    return _without_ids(views, ids)


def _without_ids(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {k: _without_ids(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_ids(v, ids) for v in value]
    if isinstance(value, str) and _is_uuid(value):
        return ids.setdefault(value, f"id-{len(ids)}")
    return value


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return len(value) == 36
