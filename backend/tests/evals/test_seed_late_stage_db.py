"""The late-stage seed on the test database (task 9.8): Aleksi's case file after months of use,
built through commands only, each step on its own day, with no model request.

With D12's reviewed parameters (`seed_rule_parameters`): saving a scenario and recomputing the
benefits run the rules engine.
"""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from typing import Any, Final, NoReturn
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from corpus_support import seed_rule_parameters
from raindeer.commands import registry
from raindeer.commands._framework import CommandServices, FrozenClock, InMemoryJobQueue
from raindeer.db.repositories import (
    DeadlineRepository,
    DecisionRepository,
    EventRepository,
    FindingRepository,
)
from raindeer.domain.findings import FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Event
from raindeer.domain.statuses import (
    DeadlineStatus,
    DocumentStatus,
    DraftStatus,
    FindingStatus,
    ScenarioStatus,
)
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import DeadlineSteps, LateStage, load_late_stage, seed_late_stage
from raindeer.queries._view import open_view
from raindeer.queries.documents import load_documents
from raindeer.queries.drafts import load_drafts
from raindeer.queries.now import load_now
from raindeer.queries.scenarios import load_scenarios
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.memory import InMemoryDocumentStore

KEYS: Final = EnvKeyProvider(b"\x5e" * 32)
GOLDEN = load_golden(GOLDEN_DIR)
# The demo's instant (`just demo`, RAINDEER_FIXED_NOW): the views read as the demo shows them.
DEMO_NOW: Final = datetime(2026, 10, 5, 6, tzinfo=UTC)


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


@pytest.fixture
async def services(db_connection: AsyncConnection) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        class_=AsyncSession,
    )
    async with factory() as session, session.begin():
        await seed_rule_parameters(session)
    yield CommandServices(
        session_factory=factory,
        key_provider=KEYS,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FrozenClock(DEMO_NOW),
        registry=registry,
    )
    # Nothing really commits, so check the deferred foreign keys here (see tests/conftest.py).
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
async def seeded(services: CommandServices) -> tuple[LateStage, UUID]:
    late = load_late_stage("aleksi")
    return late, await seed_late_stage(services, late, f"TEST-{new_id()}")


async def test_every_step_runs_on_its_own_day(
    services: CommandServices, seeded: tuple[LateStage, UUID]
) -> None:
    late, user_id = seeded
    events = await _events(services, user_id)
    first = GOLDEN[late.documents[0]].received
    assert [(e.command, e.created_at.date()) for e in events[:2]] == [
        ("register_user", first),
        ("answer_onboarding", first),
    ]
    documents = [GOLDEN[d] for d in late.documents]
    assert _days(events, "register_document") == sorted(d.received for d in documents)
    reviewed = [late.review_day(d) for d in documents if d.expected_failure is None]
    assert _days(events, "review_document") == sorted(reviewed)
    assert _days(events, "save_scenario") == sorted(s.saved_on for s in late.scenarios)
    assert _days(events, "create_draft") == sorted(d.created_on for d in late.drafts)
    moves = [s.day for d in late.drafts for s in d.statuses]
    assert _days(events, "advance_draft_status") == sorted(moves)
    for command, field in (
        ("track_deadline", "tracked"),
        ("dismiss_deadline", "dismissed"),
        ("complete_deadline", "done"),
    ):
        days = [getattr(s, field) for s in late.deadlines.values()]
        assert _days(events, command) == sorted(d for d in days if d is not None), command
    accepted = [f.accepted for f in late.findings if f.accepted is not None]
    assert _days(events, "accept_finding") == sorted(accepted)
    # The benefits recomputed once, last, on the seeding day; nothing after the demo's instant.
    assert [e.command for e in events].count("recompute_benefits") == 1
    assert (events[-1].command, events[-1].created_at.date()) == (
        "recompute_benefits",
        late.seeded_on,
    )
    assert max(e.created_at for e in events) < DEMO_NOW


async def test_the_case_file_holds_what_the_file_lists(
    services: CommandServices, seeded: tuple[LateStage, UUID]
) -> None:
    late, user_id = seeded
    async with open_view(services, user_id) as view:
        documents = (await load_documents(view)).documents
        drafts = (await load_drafts(view)).drafts
        scenarios = (await load_scenarios(view)).scenarios
        now = await load_now(view)
        decisions = {d.id: d.document_id for d in await view.repo(DecisionRepository).list()}
        deadlines = await view.repo(DeadlineRepository).list()
        findings = await view.repo(FindingRepository).list()

    expected = sorted(
        DocumentStatus.FAILED if GOLDEN[d].expected_failure else DocumentStatus.REVIEWED
        for d in late.documents
    )
    assert sorted(d.status for d in documents) == expected

    # Each found deadline as the file says, by its letter.
    letters = await _golden_ids(services, user_id, late)
    found: dict[str, DeadlineStatus] = {}
    for deadline in deadlines:
        assert deadline.source_decision_id is not None
        found[letters[decisions[deadline.source_decision_id]]] = deadline.status
    wanted = {letter: _final(steps) for letter, steps in late.deadlines.items()}
    wanted |= dict.fromkeys(late.untracked_deadlines, DeadlineStatus.PROPOSED)
    assert found == wanted

    saved = sorted((s.type, s.created_at.date()) for s in scenarios)
    assert saved == sorted((s.type, s.saved_on) for s in late.scenarios)
    assert {s.status for s in scenarios} == {ScenarioStatus.SAVED}

    # Drafts in the order they were made (UUIDv7 ids), each in its last status, with its fields.
    made = sorted(drafts, key=lambda d: d.id)
    listed = sorted(late.drafts, key=lambda d: d.created_on)
    assert len(made) == len(listed)
    for draft, steps in zip(made, listed, strict=True):
        if steps.type is not None:
            assert draft.type is steps.type
        final = steps.statuses[-1].status if steps.statuses else DraftStatus.DRAFTING
        assert draft.status is final
        assert {k: draft.fields.get(k) for k in steps.fields} == steps.fields
    assert {d.status for d in drafts} >= {DraftStatus.SUBMITTED, DraftStatus.DRAFTING}

    # Each finding the file answers in its final status, found again by no later cross-check.
    for step in late.findings:
        answered = [f for f in findings if f.kind is step.kind]
        final = FindingStatus.ACCEPTED if step.accepted else FindingStatus.DISMISSED
        assert answered and {f.status for f in answered} == {final}

    # Now: nothing left to review, to decide on a deadline, or the income mismatch.
    kinds = {f.kind for f in now.findings}
    assert not kinds & {
        FindingKind.DOCUMENT_REVIEW,
        FindingKind.DEADLINE_FOUND,
        FindingKind.INCOME_MISMATCH,
    }
    assert now.benefits


async def test_seeding_twice_gives_the_same_case_file(services: CommandServices) -> None:
    late = load_late_stage("aleksi")
    sub = f"TEST-{new_id()}"
    first = await seed_late_stage(services, late, sub)
    commands = [e.command for e in await _events(services, first)]
    second = await seed_late_stage(services, late, sub)
    assert second != first
    assert [e.command for e in await _events(services, second)] == commands
    assert [e.command for e in await _events(services, first)] == ["delete_account"]


# --- Helpers ----------------------------------------------------------------------------------


async def _events(services: CommandServices, user_id: UUID) -> list[Event]:
    async with services.session_factory() as session:
        return await EventRepository(session, user_id).list()


def _days(events: list[Event], command: str) -> list[date]:
    return sorted(e.created_at.date() for e in events if e.command == command)


async def _golden_ids(services: CommandServices, user_id: UUID, late: LateStage) -> dict[UUID, str]:
    """Each stored document's golden id: they were registered in the file's order."""
    events = await _events(services, user_id)
    stored = [e.result[0].id for e in events if e.command == "register_document"]
    return dict(zip(stored, late.documents, strict=True))


def _final(steps: DeadlineSteps) -> DeadlineStatus:
    if steps.done is not None:
        return DeadlineStatus.DONE
    if steps.dismissed is not None:
        return DeadlineStatus.DISMISSED
    return DeadlineStatus.TRACKED
