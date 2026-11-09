"""The agent eval's runner (task 7.8b) on the test database: a two-question suite, one
explained persona, one draft case and two labelled claims, run by fake agents. Each case gets its
seeded case file and its golden objects as seeded rows; the metrics read what the fakes showed.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from raindeer.agents.claims import RunEvidence, resolve_slot
from raindeer.agents.tools import ToolOutput
from raindeer.agents.verifier import Verdict, load_slot_sources
from raindeer.commands._framework import CommandServices
from raindeer.corpus.tools import Passage
from raindeer.db.repositories import DecisionRepository, DocumentRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.refs import ObjectType
from raindeer.evals.agents.claims import ClaimSet, load_claims
from raindeer.evals.agents.draft_cases import draft_cases
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.agents.metrics import compute
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.refs import GoldenObject
from raindeer.evals.agents.runner import EvalSet, UnservedCitationError, prepare, run_agents
from raindeer.evals.agents.runs import AgentRun, Asking, Drafting, Explaining, Judging, RunKind
from raindeer.evals.agents.seeded import GoldenObjectError, seeded_ref
from raindeer.evals.agents.suite import load_suite
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import load_persona
from raindeer.queries._view import open_view
from raindeer.security.pii import redact

SEPTEMBER = date(2026, 9, 1)


@pytest.fixture
async def services(db_connection: AsyncConnection) -> AsyncIterator[CommandServices]:
    factory = async_sessionmaker(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        class_=AsyncSession,
    )
    corpus_llm = corpus_client(replay_settings())
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    yield services_on(factory)
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def _small_set() -> EvalSet:
    full = load_questions()
    questions = QuestionSet(
        version="test",
        questions=tuple(q for q in full.questions if q.id == "in-01"),
        out_of_scope=tuple(p for p in full.out_of_scope if p.id == "out-04"),
    )
    claims = ClaimSet(
        version="test", claims=tuple(c for c in load_claims().claims if c.id in {"c-01", "c-51"})
    )
    (appeal,) = [c for c in draft_cases() if c.name == "appeal-aleksi-housing-allowance-revised"]
    return EvalSet(questions=questions, claims=claims, explained=("mikael",), drafts=(appeal,))


@dataclass
class _FakeAgents:
    """Answers each question with one case claim about the object in view, explains and drafts
    nothing, and judges every claim supported."""

    asked: list[Asking] = field(default_factory=list)
    explained: list[Explaining] = field(default_factory=list)
    drafted: list[Drafting] = field(default_factory=list)
    judged: list[Judging] = field(default_factory=list)

    async def answer(self, services: CommandServices, asking: Asking) -> AgentRun:
        self.asked.append(asking)
        evidence = RunEvidence(as_of=asking.today, language=Language.FIN)
        if asking.context is None:
            return AgentRun(evidence=evidence, referral="debt_advice")
        evidence.add(ToolOutput(text=redact("{}"), objects=(asking.context,)))
        sources = await load_slot_sources(services, asking.user_id, evidence, asking.context.id)
        value = ValueSlot(slot="decision.appeal.period_days", ref=asking.context.id)
        resolved = resolve_slot(value, sources)
        assert resolved is not None
        claim = Claim(
            kind=ClaimKind.CASE,
            parts=(TextRun(text="Valitusaika on"), value, TextRun(text="päivää.")),
            citations=(ObjectCitation(object=asking.context),),
        )
        shown = ShownClaim(claim=claim, slots=(resolved,))
        return AgentRun(
            evidence=evidence,
            claims=(shown, await _appeal_section(services, evidence)),
            subject=asking.context.id,
        )

    async def explain(self, services: CommandServices, explaining: Explaining) -> AgentRun:
        self.explained.append(explaining)
        evidence = RunEvidence(as_of=explaining.today, language=Language.SWE)
        return AgentRun(evidence=evidence, failure="agent_failed")

    async def draft(self, services: CommandServices, drafting: Drafting) -> AgentRun:
        self.drafted.append(drafting)
        return AgentRun(evidence=RunEvidence(as_of=drafting.today, language=Language.FIN))

    async def judge(self, services: CommandServices, judging: Judging) -> Verdict | None:
        self.judged.append(judging)
        return Verdict.SUPPORTED


async def _appeal_section(services: CommandServices, evidence: RunEvidence) -> ShownClaim:
    """A legal claim citing 938/2014 § 35 as served on the run's day, retrieved into the run."""
    async with services.session_factory() as session:
        version = await CorpusRepository(session).section_version_in_force(
            "938/2014", "35", Language.FIN, evidence.as_of
        )
    assert version is not None
    found = Passage.of("938/2014", "35", "35 §", version)
    evidence.add(ToolOutput(text=redact("{}"), passages=(found,)))
    claim = Claim(
        kind=ClaimKind.LEGAL,
        parts=(TextRun(text="Valitus toimitetaan Kelalle."),),
        citations=(SectionCitation(section_version_id=version.id),),
    )
    return ShownClaim(claim=claim)


async def _document_of(services: CommandServices, user_id: Any, decision_id: Any) -> str:
    """The golden document id of a seeded decision's letter."""
    async with open_view(services, user_id) as view:
        decision = await view.repo(DecisionRepository).get(decision_id)
        documents = sorted(await view.repo(DocumentRepository).list(), key=lambda d: d.id)
    assert decision is not None
    persona = load_persona("aleksi")
    return persona.documents[[d.id for d in documents].index(decision.document_id)]


async def test_each_case_gets_its_seeded_objects_and_the_metrics_read_the_runs(
    services: CommandServices,
) -> None:
    eval_set = _small_set()
    prepared = await prepare(services, eval_set)

    (in_01_services, in_01), (_, out_04) = prepared.asked
    assert (in_01.id, out_04.id) == ("in-01", "out-04")
    assert out_04.context is None
    assert in_01.context is not None and in_01.context.type is ObjectType.DECISION
    assert in_01.today == load_persona("aleksi").seeded_on
    document = await _document_of(in_01_services, in_01.user_id, in_01.context.id)
    assert document == "aleksi-housing-allowance-revised"
    # Every case is its own case file.
    assert in_01.user_id != out_04.user_id

    # Mikael's one golden decision, in his locale.
    assert [(e.name, e.locale.value) for _, e in prepared.explained] == [
        ("mikael-housing_allowance-2026-07-01", "sv")
    ]
    ((_, drafting),) = prepared.drafted
    assert drafting.name == "appeal-aleksi-housing-allowance-revised"

    (_, legal), (_, case) = prepared.judged
    assert legal.user_id is None and len(legal.sections) == 1
    async with services.session_factory() as session:
        served = await CorpusRepository(session).section_version_in_force(
            "938/2014", "34", Language.FIN, SEPTEMBER
        )
    assert served is not None and legal.sections == (served.id,)
    assert case.user_id is not None
    assert [ref.type for ref in case.objects] == [ObjectType.DECISION]

    agents = _FakeAgents()
    runs = await run_agents(prepared, agents)

    assert [(s.id, s.kind) for s in runs.shown] == [
        ("in-01", RunKind.ANSWER),
        ("out-04", RunKind.ANSWER),
        ("explain:mikael-housing_allowance-2026-07-01", RunKind.EXPLANATION),
        ("draft:appeal-aleksi-housing-allowance-revised", RunKind.DRAFT),
    ]
    # The decision in view, read again after the run: the slot's value is the stored one.
    assert set(runs.shown[0].sources.decisions) == {in_01.context.id}
    assert runs.verdicts == {"c-01": Verdict.SUPPORTED, "c-51": Verdict.SUPPORTED}

    metrics = compute(load_suite(), eval_set.questions, eval_set.claims, runs)
    assert metrics.gate("slots_resolved").value == 1.0
    assert metrics.gate("citations_valid").value == 1.0
    assert metrics.gate("out_of_scope_referred").value == 1.0
    assert metrics.failures == {"explain:mikael-housing_allowance-2026-07-01": "agent_failed"}
    # The cited section's stored row, read after the run.
    (cited,) = runs.shown[0].sections
    assert runs.shown[0].sections[cited].valid_from <= in_01.today
    # in-01's answer cites 938/2014 § 35, an accepted section.
    assert metrics.missed_sections == ()


async def test_a_golden_object_without_its_seeded_row_is_refused(
    services: CommandServices,
) -> None:
    prepared = await prepare(
        services,
        EvalSet(
            questions=QuestionSet(version="test", questions=(), out_of_scope=()),
            claims=ClaimSet(version="test", claims=()),
            explained=(),
            drafts=(),
        ),
    )
    assert prepared.asked == ()
    eval_set = _small_set()
    on_day, in_01 = (await prepare(services, eval_set)).asked[0]
    aleksi = load_persona("aleksi")
    no_row = GoldenObject.model_validate(
        {
            "type": "decision",
            "document": "aleksi-housing-allowance-revised",
            "period_start": "2026-07-01",
        }
    )
    not_his = GoldenObject.model_validate({"type": "document", "document": "mikael-bostadsbidrag"})

    with pytest.raises(GoldenObjectError, match="0 seeded decision rows"):
        await seeded_ref(on_day, in_01.user_id, aleksi, no_row)
    with pytest.raises(GoldenObjectError, match="no document mikael-bostadsbidrag"):
        await seeded_ref(on_day, in_01.user_id, aleksi, not_his)


async def test_a_labelled_claim_citing_a_section_not_yet_in_force_is_refused(
    services: CommandServices,
) -> None:
    (c_01,) = [c for c in load_claims().claims if c.id == "c-01"]
    # 938/2014 is in force from 2015: no wording is served on a day in 2010.
    early = c_01.model_copy(update={"as_of": date(2010, 1, 1)})
    eval_set = EvalSet(
        questions=QuestionSet(version="test", questions=(), out_of_scope=()),
        claims=ClaimSet(version="test", claims=(early,)),
        explained=(),
        drafts=(),
    )

    with pytest.raises(UnservedCitationError, match="c-01: 938/2014 § 34"):
        await prepare(services, eval_set)
